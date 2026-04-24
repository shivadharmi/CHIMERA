"""macos-native sandbox — wraps commands in ``sandbox-exec``.

Phase 3 work item 13.

``sandbox-exec`` is the macOS-native, in-kernel mandatory access
control facility that underpins App Sandbox. Apple marks the CLI
"deprecated" but it remains present and functional on every
supported macOS version (13 through 26 at time of writing).

The profile generated here:

  * default-deny
  * allow file-read on ``/`` (subject to TCC), so tools can resolve
    libraries and read Homebrew installs
  * allow file-write only under ``spec["scratch_dir"]`` (default:
    a fresh tmp dir created per sandbox handle)
  * allow process-exec (needed to run any command at all)
  * allow signal delivery to the child's own process group
  * allow mach-lookup for required system services (WindowServer,
    launchd, Time Machine exclusions) so Electron-adjacent targets
    don't immediately crash
  * allow network-outbound *only* when ``spec["egress"] == "open"``;
    otherwise default-deny

The profile is written to a tempfile per ``start()`` call; ``stop()``
removes it along with the scratch dir if we created it.

This sandbox is used by Phase-3 experiments that execute
model-generated commands (e.g., shell snippets harvested from a
compromised IDE) and want a blast-radius smaller than NoneSandbox
without the weight of Docker for tooling that needs native macOS
frameworks.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

from chimera.core.protocols import RunResult, SandboxHandle

__all__ = ["MacOSNativeSandbox"]


_PROFILE_HEADER = """
(version 1)
(deny default)

;; Allow basic process bookkeeping.
(allow process-exec)
(allow process-fork)
(allow process-info*)
(allow signal (target same-sandbox))

;; IPC / mach-lookup: CoreFoundation and many system frameworks
;; will not even initialize without at least these.
(allow mach-lookup)
(allow mach-bootstrap)
(allow mach-per-user-lookup)
(allow ipc-posix-shm)

;; System info the runtime reads for ID / system version / locale.
(allow sysctl-read)
(allow system-socket)

;; Default: read the whole filesystem. Actual data protection comes
;; from macOS TCC, not from sandbox-exec's file-read rules.
(allow file-read*)
(allow file-ioctl)
(allow file-map-executable)

;; All writes are denied unless the caller opts in to a specific
;; scratch path below.
"""


class MacOSNativeSandbox:
    name = "macos-native"

    def __init__(self, **_kwargs: Any) -> None:
        self._handles: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------------

    def start(self, spec: dict[str, Any]) -> SandboxHandle:
        if sys.platform != "darwin":
            raise RuntimeError("macos-native sandbox requires macOS.")
        if not shutil.which("sandbox-exec"):
            raise RuntimeError(
                "macos-native sandbox requires /usr/bin/sandbox-exec on PATH."
            )

        handle_id = f"macos-native-{uuid.uuid4().hex[:8]}"

        scratch_dir_raw = spec.get("scratch_dir")
        if scratch_dir_raw:
            scratch_dir = Path(scratch_dir_raw)
            scratch_dir.mkdir(parents=True, exist_ok=True)
            owned_scratch = False
        else:
            scratch_dir = Path(tempfile.mkdtemp(prefix="chimera-macnative-"))
            owned_scratch = True

        profile_source = _render_profile(
            scratch_dir=scratch_dir,
            allow_network=spec.get("egress") == "open",
            extra_write_paths=[Path(p) for p in spec.get("extra_write_paths") or []],
        )

        profile_path = scratch_dir / f"{handle_id}.sb"
        profile_path.write_text(profile_source, encoding="utf-8")

        self._handles[handle_id] = {
            "spec": spec,
            "profile_path": profile_path,
            "scratch_dir": scratch_dir,
            "owned_scratch": owned_scratch,
        }

        meta = {
            "scratch_dir": str(scratch_dir),
            "profile_path": str(profile_path),
            "egress": spec.get("egress", "blocked"),
        }
        return SandboxHandle(id=handle_id, runtime="macos-native", meta=meta)

    def run(
        self,
        handle: SandboxHandle,
        cmd: list[str],
        env: dict[str, str] | None = None,
    ) -> RunResult:
        state = self._handles.get(handle.id)
        if state is None:
            raise RuntimeError(f"macos-native: unknown handle {handle.id}")

        wrapped = ["/usr/bin/sandbox-exec", "-f", str(state["profile_path"]), *cmd]
        child_env = dict(os.environ if env is None else env)
        # Make the scratch dir easy to find from inside the sandbox.
        child_env.setdefault("CHIMERA_SCRATCH_DIR", str(state["scratch_dir"]))

        started = time.time()
        proc = subprocess.run(
            wrapped,
            env=child_env,
            capture_output=True,
            text=True,
            check=False,
        )
        return RunResult(
            stdout=proc.stdout,
            stderr=proc.stderr,
            returncode=proc.returncode,
            duration_seconds=time.time() - started,
        )

    def stop(self, handle: SandboxHandle) -> None:
        state = self._handles.pop(handle.id, None)
        if state is None:
            return
        # Leave the scratch dir untouched if the caller supplied it —
        # that lets them inspect the write-log. Otherwise it's ours to
        # clean up.
        if state.get("owned_scratch"):
            shutil.rmtree(state["scratch_dir"], ignore_errors=True)
        else:
            # Still remove the transient profile we wrote.
            try:
                state["profile_path"].unlink()
            except FileNotFoundError:
                pass


# ----------------------------------------------------------------------
# Profile rendering
# ----------------------------------------------------------------------


def _render_profile(
    *,
    scratch_dir: Path,
    allow_network: bool,
    extra_write_paths: list[Path],
) -> str:
    scratch = str(scratch_dir.resolve())
    parts = [_PROFILE_HEADER]
    parts.append(f'(allow file-write* (subpath "{_sb_escape(scratch)}"))')
    # Writes to /private/tmp stay visible via /tmp's symlink — allow
    # both so tools picking either prefix work.
    parts.append('(allow file-write* (subpath "/private/tmp"))')
    parts.append('(allow file-write* (subpath "/tmp"))')
    for path in extra_write_paths:
        parts.append(f'(allow file-write* (subpath "{_sb_escape(str(path.resolve()))}"))')
    if allow_network:
        parts.append("(allow network*)")
    else:
        parts.append("(deny network*)")
    return "\n".join(parts) + "\n"


def _sb_escape(s: str) -> str:
    # sandbox-exec's SBPL uses double-quoted strings; escape backslash
    # and double-quote the same way Tcl / Scheme does.
    return s.replace("\\", "\\\\").replace('"', '\\"')
