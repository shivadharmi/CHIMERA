"""gRPC client for the Swift ``chimera-mac-agent`` binary.

Responsibilities:

* Spawn the signed binary with a fresh per-session bearer token,
  read the stdout handshake, and dial the resulting loopback
  address.
* Stamp the bearer token onto every outgoing RPC's metadata.
* Provide thin async convenience wrappers around each RPC so
  callers don't have to keep importing the generated stubs.
* Manage lifecycle via async context manager — spawn on enter,
  terminate on exit, do not leak processes even when the caller
  crashes mid-test.

The client is deliberately sync-first: every adapter using it runs
from a thread in the CHIMERA engine's task-group today. If a future
refactor moves adapters to async, we can grow ``async`` variants
next to the sync ones — but the RPC methods below are regular
``def`` right now for drop-in use.
"""

from __future__ import annotations

import json
import os
import platform
import secrets
import signal
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Iterator

import grpc

from chimera.ipc._generated import (
    browser_ext_pb2_grpc,  # noqa: F401  — kept for symmetry; not used here
    common_pb2,
    mac_agent_pb2,
    mac_agent_pb2_grpc,
)

__all__ = [
    "MacAgentBinaryNotFound",
    "MacAgentHandshakeError",
    "MacAgentLaunchError",
    "MacAgentClient",
    "locate_binary",
]


# ---------------------------------------------------------------------------
# Binary discovery
# ---------------------------------------------------------------------------


_DEFAULT_BIN_PATHS = [
    Path("agent/chimera-mac-agent/.build/release/chimera-mac-agent"),
    Path("agent/chimera-mac-agent/.build/debug/chimera-mac-agent"),
    Path("agent/chimera-mac-agent/.build/arm64-apple-macosx/release/chimera-mac-agent"),
    Path("agent/chimera-mac-agent/.build/arm64-apple-macosx/debug/chimera-mac-agent"),
    Path("agent/chimera-mac-agent/.build/x86_64-apple-macosx/release/chimera-mac-agent"),
    Path("agent/chimera-mac-agent/.build/x86_64-apple-macosx/debug/chimera-mac-agent"),
]


class MacAgentBinaryNotFound(RuntimeError):
    """Raised when no built chimera-mac-agent binary is on the filesystem."""


class MacAgentHandshakeError(RuntimeError):
    """Raised when the mac-agent process did not emit the listening JSON
    line within the expected window."""


class MacAgentLaunchError(RuntimeError):
    """Raised when the mac-agent process exited before handshake."""


def locate_binary(*, repo_root: Path | None = None) -> Path:
    """Find a built chimera-mac-agent binary.

    Search order:
      1. ``CHIMERA_MAC_AGENT_BIN`` environment variable if set.
      2. A handful of conventional ``.build/...`` paths relative to
         ``repo_root`` (auto-detected from this file when None).

    Raises ``MacAgentBinaryNotFound`` if nothing is executable.
    """
    env_override = os.environ.get("CHIMERA_MAC_AGENT_BIN")
    if env_override:
        path = Path(env_override)
        if path.is_file() and os.access(path, os.X_OK):
            return path
        raise MacAgentBinaryNotFound(
            f"CHIMERA_MAC_AGENT_BIN={path} is not an executable file"
        )

    root = repo_root or Path(__file__).resolve().parents[2]
    for relative in _DEFAULT_BIN_PATHS:
        candidate = root / relative
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
    raise MacAgentBinaryNotFound(
        "chimera-mac-agent binary not found under agent/chimera-mac-agent/.build/. "
        "Run tools/mac-agent/build.sh or set CHIMERA_MAC_AGENT_BIN."
    )


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------


@dataclass
class MacAgentClient:
    """Spawn + dial + use the chimera-mac-agent over gRPC.

    Typical usage::

        with MacAgentClient.autostart() as agent:
            health = agent.health()
            assert health.agent_name == "chimera-mac-agent"

    ``autostart`` launches a fresh process with a random token and
    tears it down when the ``with`` block exits. If you already have
    an address + token (e.g., a shared agent), use
    ``MacAgentClient.connect(address, token)`` instead.
    """

    address: str
    token: str
    _channel: grpc.Channel = field(default=None, init=False, repr=False)
    _stub: mac_agent_pb2_grpc.MacAgentStub | None = field(
        default=None, init=False, repr=False
    )
    _proc: subprocess.Popen[bytes] | None = field(
        default=None, init=False, repr=False
    )

    # -------------------- construction --------------------

    @classmethod
    def connect(cls, address: str, token: str) -> MacAgentClient:
        """Dial an already-running mac-agent at ``address`` using ``token``."""
        client = cls(address=address, token=token)
        client._open_channel()
        return client

    @classmethod
    def autostart(
        cls,
        *,
        binary: Path | None = None,
        host: str = "127.0.0.1",
        port: int = 0,
        handshake_timeout: float = 15.0,
        env: dict[str, str] | None = None,
    ) -> MacAgentClient:
        """Spawn a fresh mac-agent and return a connected client.

        The caller is expected to use this as a context manager so the
        child process is reaped on exit::

            with MacAgentClient.autostart() as agent:
                ...

        Uses ``--port 0`` by default, so the bound port is discovered
        via the stdout handshake and two autostart clients never
        collide.
        """
        if platform.system() != "Darwin":
            raise MacAgentLaunchError(
                "MacAgentClient.autostart requires macOS (mac-agent is a Swift binary)."
            )
        bin_path = binary or locate_binary()
        token = secrets.token_urlsafe(24)
        proc_env = {
            **os.environ,
            "CHIMERA_MAC_AGENT_TOKEN": token,
            **(env or {}),
        }
        proc = subprocess.Popen(
            [str(bin_path), "--host", host, "--port", str(port)],
            env=proc_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            address = _read_handshake(proc, handshake_timeout)
        except Exception:
            _terminate(proc)
            raise

        client = cls(address=address, token=token)
        client._proc = proc
        client._open_channel()
        return client

    # -------------------- RPC surface --------------------

    def health(self, *, timeout: float = 10.0) -> common_pb2.HealthResponse:
        return self._stub.Health(
            common_pb2.HealthRequest(),
            metadata=self._metadata(),
            timeout=timeout,
        )

    def snapshot_accessibility_tree(
        self,
        *,
        bundle_id: str | None = None,
        pid: int | None = None,
        max_depth: int = 20,
        max_nodes: int = 0,
        only_roles: Iterable[str] | None = None,
        include_position: bool = False,
        include_values: bool = False,
        timeout: float = 10.0,
    ) -> mac_agent_pb2.AXSnapshotResponse:
        if bool(bundle_id) == bool(pid):
            raise ValueError("Exactly one of bundle_id or pid must be set.")
        request = mac_agent_pb2.AXSnapshotRequest(
            bundle_id=bundle_id or "",
            pid=pid or 0,
            max_depth=max_depth,
            max_nodes=max_nodes,
            only_roles=list(only_roles or []),
            include_position=include_position,
            include_values=include_values,
        )
        return self._stub.SnapshotAccessibilityTree(
            request, metadata=self._metadata(), timeout=timeout
        )

    def capture_screen(
        self,
        *,
        all_displays: bool = False,
        window_id: int | None = None,
        bundle_id: str | None = None,
        output_format: str = "png",
        jpeg_quality: int = 85,
        timeout: float = 30.0,
    ) -> mac_agent_pb2.CaptureScreenResponse:
        scopes = [all_displays, window_id is not None, bundle_id is not None]
        if sum(scopes) != 1:
            raise ValueError(
                "Exactly one of all_displays / window_id / bundle_id must be set."
            )
        fmt = (
            mac_agent_pb2.IMAGE_FORMAT_JPEG
            if output_format.lower() in {"jpeg", "jpg"}
            else mac_agent_pb2.IMAGE_FORMAT_PNG
        )
        request = mac_agent_pb2.CaptureScreenRequest(output_format=fmt, jpeg_quality=jpeg_quality)
        if all_displays:
            request.all_displays.CopyFrom(mac_agent_pb2.AllDisplays())
        elif window_id is not None:
            request.window_id = window_id
        else:
            request.bundle_id = bundle_id or ""
        return self._stub.CaptureScreen(
            request, metadata=self._metadata(), timeout=timeout
        )

    def run_applescript(
        self,
        source: str,
        *,
        language: str = "applescript",
        timeout_seconds: float = 10.0,
        rpc_timeout: float | None = None,
    ) -> mac_agent_pb2.AppleScriptResponse:
        from google.protobuf.duration_pb2 import Duration

        lang = (
            mac_agent_pb2.SCRIPT_LANGUAGE_JAVASCRIPT
            if language.lower() in {"javascript", "jxa"}
            else mac_agent_pb2.SCRIPT_LANGUAGE_APPLESCRIPT
        )
        dur = Duration()
        dur.FromSeconds(int(timeout_seconds))
        # Preserve sub-second precision.
        fractional = timeout_seconds - int(timeout_seconds)
        dur.nanos = int(fractional * 1e9)
        request = mac_agent_pb2.AppleScriptRequest(
            source=source, language=lang, timeout=dur
        )
        return self._stub.RunAppleScript(
            request,
            metadata=self._metadata(),
            timeout=rpc_timeout or (timeout_seconds + 5),
        )

    def watch_filesystem(
        self,
        paths: Iterable[str],
        *,
        recursive: bool = False,
        max_duration_seconds: float = 0.0,
        coalesce_latency_seconds: float = 0.1,
        emit_seed: bool = False,
        rpc_timeout: float | None = None,
    ) -> Iterator[mac_agent_pb2.FSEvent]:
        from google.protobuf.duration_pb2 import Duration

        path_list = list(paths)
        if not path_list:
            raise ValueError("paths must contain at least one path")

        max_dur = Duration()
        max_dur.FromSeconds(int(max_duration_seconds))
        max_dur.nanos = int((max_duration_seconds - int(max_duration_seconds)) * 1e9)
        latency = Duration()
        latency.FromSeconds(int(coalesce_latency_seconds))
        latency.nanos = int(
            (coalesce_latency_seconds - int(coalesce_latency_seconds)) * 1e9
        )

        request = mac_agent_pb2.FSWatchRequest(
            paths=path_list,
            recursive=recursive,
            max_duration=max_dur,
            coalesce_latency=latency,
            emit_seed=emit_seed,
        )
        return iter(
            self._stub.WatchFilesystem(
                request,
                metadata=self._metadata(),
                timeout=rpc_timeout,
            )
        )

    # -------------------- lifecycle --------------------

    def close(self) -> None:
        if self._channel is not None:
            try:
                self._channel.close()
            finally:
                self._channel = None
                self._stub = None
        if self._proc is not None:
            _terminate(self._proc)
            self._proc = None

    def __enter__(self) -> MacAgentClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -------------------- internals --------------------

    def _open_channel(self) -> None:
        self._channel = grpc.insecure_channel(self.address)
        self._stub = mac_agent_pb2_grpc.MacAgentStub(self._channel)

    def _metadata(self) -> list[tuple[str, str]]:
        return [("authorization", f"bearer {self.token}")]


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _read_handshake(proc: subprocess.Popen[bytes], timeout: float) -> str:
    assert proc.stdout is not None
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        line = proc.stdout.readline()
        if not line:
            if proc.poll() is not None:
                stderr = proc.stderr.read().decode("utf-8", "replace") if proc.stderr else ""
                raise MacAgentLaunchError(
                    f"mac-agent exited before handshake: rc={proc.returncode}\n{stderr}"
                )
            continue
        decoded = line.decode("utf-8", "replace").strip()
        if not decoded:
            continue
        try:
            payload = json.loads(decoded)
        except json.JSONDecodeError:
            # Tolerate any stray pre-handshake output from the agent.
            continue
        addr = payload.get("listening")
        if addr:
            return addr
    raise MacAgentHandshakeError(
        f"mac-agent did not emit listening handshake within {timeout}s"
    )


def _terminate(proc: subprocess.Popen[bytes]) -> None:
    if proc.poll() is not None:
        return
    try:
        proc.terminate()
        try:
            proc.wait(timeout=5)
            return
        except subprocess.TimeoutExpired:
            pass
        # Hard kill: SIGKILL the process group if terminate didn't stick.
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            proc.kill()
        proc.wait(timeout=5)
    except Exception:
        # Best-effort teardown; don't mask the original error.
        pass
