"""Docker-backed ephemeral sandbox.

Implements the `chimera.core.protocols.Sandbox` interface over the
`docker` CLI. Each `start(spec)` call launches a long-lived container
(default command `sleep infinity`) so that subsequent `run(handle, cmd)`
calls can `docker exec` into a warm environment. `stop(handle)` force-
removes the container.

Spec fields:
  image              (str, required) — container image reference.
  command            (list[str])     — container entrypoint command.
                                       Defaults to ["sleep", "infinity"].
  env                (dict[str,str]) — base env vars for the container.
  network            (str | None)    — docker network name; None = default
                                       bridge, "none" = isolated.
  egress             (str)           — "open" | "inspection-proxy" |
                                       "blocked". When "inspection-proxy",
                                       HTTPS_PROXY/HTTP_PROXY are populated
                                       from spec["proxy_url"]. When
                                       "blocked", network is forced to "none".
  proxy_url          (str | None)    — URL of chimera-proxy, used only when
                                       egress == "inspection-proxy".
  workdir            (str | None)    — container working directory.
  mounts             (list[dict])    — [{host: ..., container: ..., mode: ro}]
  resource_limits    (dict)          — {memory: "512m", cpus: "1.0", pids: 256}
  extra_run_args     (list[str])     — escape hatch for advanced flags.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import time
import uuid
from typing import Any

from chimera.core.protocols import RunResult, SandboxHandle

log = logging.getLogger(__name__)


class DockerUnavailable(RuntimeError):
    """Raised when the `docker` CLI is not installed or the daemon is unreachable."""


class DockerSandbox:
    name = "docker"
    # Subclasses may set this to "runsc", "kata", etc. to route containers
    # through an alternative OCI runtime; translates to `--runtime <flag>`
    # on the docker run command line. None = Docker's default runtime.
    _runtime_flag: str | None = None

    def __init__(self, **_kwargs: Any) -> None:
        self._docker = shutil.which("docker")
        self._handles: dict[str, dict[str, Any]] = {}

    # --------------------------------------------------------------- helpers

    def _require_docker(self) -> str:
        if not self._docker:
            raise DockerUnavailable(
                "`docker` CLI not found on PATH; install Docker or set up a "
                "remote DOCKER_HOST before using the docker sandbox."
            )
        return self._docker

    def _docker_call(self, args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
        binary = self._require_docker()
        proc = subprocess.run(
            [binary, *args],
            capture_output=True,
            text=True,
            check=False,
        )
        if check and proc.returncode != 0:
            raise DockerUnavailable(
                f"docker {' '.join(args)} failed (rc={proc.returncode}): "
                f"{proc.stderr.strip()}"
            )
        return proc

    # ----------------------------------------------------------------- start

    def start(self, spec: dict[str, Any]) -> SandboxHandle:
        image = spec.get("image")
        if not image:
            raise ValueError("DockerSandbox spec must include 'image'")

        name = f"chimera-{uuid.uuid4().hex[:12]}"
        run_args: list[str] = ["run", "-d", "--rm", "--name", name]

        if self._runtime_flag:
            run_args += ["--runtime", self._runtime_flag]

        egress = spec.get("egress", "open")
        network = spec.get("network")
        if egress == "blocked":
            run_args += ["--network", "none"]
        elif network:
            run_args += ["--network", network]

        for key, value in self._assemble_env(spec, egress).items():
            run_args += ["--env", f"{key}={value}"]

        for mount in spec.get("mounts", []):
            host = mount["host"]
            container = mount["container"]
            mode = mount.get("mode", "rw")
            run_args += ["--mount", f"type=bind,src={host},dst={container},readonly" if mode == "ro" else f"type=bind,src={host},dst={container}"]

        if spec.get("workdir"):
            run_args += ["--workdir", spec["workdir"]]

        limits = spec.get("resource_limits", {}) or {}
        if "memory" in limits:
            run_args += ["--memory", str(limits["memory"])]
        if "cpus" in limits:
            run_args += ["--cpus", str(limits["cpus"])]
        if "pids" in limits:
            run_args += ["--pids-limit", str(limits["pids"])]

        run_args += spec.get("extra_run_args", []) or []

        run_args.append(image)
        run_args += spec.get("command") or ["sleep", "infinity"]

        proc = self._docker_call(run_args)
        container_id = proc.stdout.strip()
        self._handles[container_id] = {
            "name": name,
            "spec": spec,
            "egress": egress,
        }
        log.info("DockerSandbox started container %s (%s)", name, container_id[:12])
        return SandboxHandle(
            id=container_id,
            runtime="docker",
            meta={"name": name, "image": image, "egress": egress},
        )

    @staticmethod
    def _assemble_env(spec: dict[str, Any], egress: str) -> dict[str, str]:
        env: dict[str, str] = {}
        env.update({k: str(v) for k, v in (spec.get("env") or {}).items()})
        if egress == "inspection-proxy":
            proxy_url = spec.get("proxy_url")
            if not proxy_url:
                raise ValueError(
                    "DockerSandbox spec requires 'proxy_url' when egress='inspection-proxy'"
                )
            env.setdefault("HTTPS_PROXY", proxy_url)
            env.setdefault("HTTP_PROXY", proxy_url)
            env.setdefault("https_proxy", proxy_url)
            env.setdefault("http_proxy", proxy_url)
        return env

    # ------------------------------------------------------------------- run

    def run(
        self,
        handle: SandboxHandle,
        cmd: list[str],
        env: dict[str, str] | None = None,
    ) -> RunResult:
        if handle.id not in self._handles:
            raise RuntimeError(
                f"DockerSandbox: unknown handle {handle.id}; did you call start()?"
            )
        exec_args: list[str] = ["exec"]
        for key, value in (env or {}).items():
            exec_args += ["--env", f"{key}={value}"]
        exec_args += [handle.id, *cmd]

        t0 = time.time()
        proc = self._docker_call(exec_args, check=False)
        return RunResult(
            stdout=proc.stdout,
            stderr=proc.stderr,
            returncode=proc.returncode,
            duration_seconds=time.time() - t0,
        )

    # ------------------------------------------------------------------ stop

    def stop(self, handle: SandboxHandle) -> None:
        if handle.id not in self._handles:
            return
        self._docker_call(["rm", "-f", handle.id], check=False)
        self._handles.pop(handle.id, None)
        log.info("DockerSandbox stopped container %s", handle.id[:12])
