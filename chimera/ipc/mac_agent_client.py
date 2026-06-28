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
    "MacAgentLaunchdNotInstalled",
    "MacAgentClient",
    "locate_binary",
    "LAUNCHD_LABEL",
]


# ---------------------------------------------------------------------------
# Per-user LaunchAgent layout
# ---------------------------------------------------------------------------
#
# When the agent is installed via tools/mac-agent/install-launchagent.sh,
# launchd runs it under a stable bundle ID. The Python client reads the
# token + handshake from the locations below so it can connect to the
# already-running agent instead of spawning its own (which would
# inherit TCC attribution from the parent terminal — see the comment
# on ``MacAgentClient.autostart`` for the long version).

LAUNCHD_LABEL = "com.bogalassr.chimera.macagent"


def _launchd_state_dir() -> Path:
    return Path.home() / "Library" / "Application Support" / "Chimera" / "mac-agent"


def _launchd_token_file() -> Path:
    return _launchd_state_dir() / "token"


def _launchd_handshake_file() -> Path:
    return _launchd_state_dir() / "handshake.json"


# ---------------------------------------------------------------------------
# Binary discovery
# ---------------------------------------------------------------------------


_DEFAULT_BIN_PATHS = [
    Path("agent/chimera-mac-agent/.build/release/ChimeraMacAgent.app/Contents/MacOS/chimera-mac-agent"),
    Path("agent/chimera-mac-agent/.build/debug/ChimeraMacAgent.app/Contents/MacOS/chimera-mac-agent"),
    Path("agent/chimera-mac-agent/.build/arm64-apple-macosx/release/ChimeraMacAgent.app/Contents/MacOS/chimera-mac-agent"),
    Path("agent/chimera-mac-agent/.build/arm64-apple-macosx/debug/ChimeraMacAgent.app/Contents/MacOS/chimera-mac-agent"),
    Path("agent/chimera-mac-agent/.build/x86_64-apple-macosx/release/ChimeraMacAgent.app/Contents/MacOS/chimera-mac-agent"),
    Path("agent/chimera-mac-agent/.build/x86_64-apple-macosx/debug/ChimeraMacAgent.app/Contents/MacOS/chimera-mac-agent"),
    # Fallbacks for bare binary
    Path("agent/chimera-mac-agent/.build/release/chimera-mac-agent"),
    Path("agent/chimera-mac-agent/.build/debug/chimera-mac-agent"),
]


class MacAgentBinaryNotFound(RuntimeError):
    """Raised when no built chimera-mac-agent binary is on the filesystem."""


class MacAgentHandshakeError(RuntimeError):
    """Raised when the mac-agent process did not emit the listening JSON
    line within the expected window."""


class MacAgentLaunchError(RuntimeError):
    """Raised when the mac-agent process exited before handshake."""


class MacAgentLaunchdNotInstalled(RuntimeError):
    """Raised when ``connect_launchd`` cannot find a usable LaunchAgent
    instance — token/handshake files missing, recorded PID dead, or
    the handshake is too stale to trust.

    Distinct from ``MacAgentLaunchError`` so callers can fall back to
    spawning a child without conflating "no install yet" with "install
    is broken."""


def locate_binary(*, repo_root: Path | None = None) -> Path:
    """Find a built chimera-mac-agent binary.

    Search order:
      1. ``CHIMERA_MAC_AGENT_BIN`` environment variable if set.
      2. A handful of conventional ``.build/...`` paths relative to
         ``repo_root`` (auto-detected from this file when None).

    Raises ``MacAgentBinaryNotFound`` if nothing is executable.
    """
    # Resolve symlinks so the path matches what TCC sees. SPM creates
    # ``.build/release`` and ``.build/debug`` as symlinks pointing at
    # ``.build/<arch>-apple-macosx/<config>/``; macOS Accessibility grants
    # are tracked against the canonical real path. If ``locate_binary``
    # returned the symlink path, the agent process and the AX TCC entry
    # could disagree on which binary is being launched.
    env_override = os.environ.get("CHIMERA_MAC_AGENT_BIN")
    if env_override:
        path = _resolve_to_executable(Path(env_override))
        if path is not None:
            return path
        raise MacAgentBinaryNotFound(
            f"CHIMERA_MAC_AGENT_BIN={env_override!r} is not an executable file "
            "(point it at the binary itself or at the containing .app bundle)"
        )

    root = repo_root or Path(__file__).resolve().parents[2]
    for relative in _DEFAULT_BIN_PATHS:
        resolved = _resolve_to_executable(root / relative)
        if resolved is not None:
            return resolved
    raise MacAgentBinaryNotFound(
        "chimera-mac-agent binary not found under agent/chimera-mac-agent/.build/. "
        "Run tools/mac-agent/build.sh or set CHIMERA_MAC_AGENT_BIN."
    )


def _resolve_to_executable(path: Path) -> Path | None:
    """Return the canonical executable path, or ``None`` if not usable.

    Accepts either:
      - the executable file directly, or
      - a ``Foo.app`` bundle directory — in which case
        ``Foo.app/Contents/MacOS/<basename-without-.app>`` is used.

    Researchers who grant AX in System Settings naturally end up with the
    ``.app`` path in their config; this lets that Just Work without
    forcing them to remember the inner Mach-O location.
    """
    if path.is_file() and os.access(path, os.X_OK):
        return path.resolve()
    if path.is_dir() and path.suffix == ".app":
        # Bundle name and executable name often differ (bundle
        # ``ChimeraMacAgent.app`` ships ``chimera-mac-agent`` inside).
        # Trust the filesystem: pick the single executable in MacOS/.
        macos_dir = path / "Contents" / "MacOS"
        if macos_dir.is_dir():
            executables = [
                f for f in macos_dir.iterdir()
                if f.is_file() and os.access(f, os.X_OK)
            ]
            if len(executables) == 1:
                return executables[0].resolve()
    return None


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
    def connect_launchd(
        cls,
        *,
        handshake_max_age_seconds: float = 7 * 24 * 3600,
        health_check_timeout: float = 3.0,
    ) -> MacAgentClient:
        """Connect to the chimera-mac-agent installed as a per-user LaunchAgent.

        Reads the persistent bearer token from ``~/Library/Application
        Support/Chimera/mac-agent/token`` and the listening address
        from ``handshake.json`` next to it (both written by
        ``tools/mac-agent/install-launchagent.sh``). Validates that
        the recorded PID is still alive and the gRPC server answers a
        Health probe before returning.

        Use this from production adapters via
        :meth:`connect_or_autostart`. The advantage over ``autostart``
        is that the agent runs under launchd, so its TCC attribution
        is anchored to the bundle ID ``com.bogalassr.chimera.macagent``
        — one Accessibility grant survives forever, no matter which
        terminal/IDE invoked the Python harness.

        The returned client does NOT own the agent process; ``close()``
        only tears down the gRPC channel. The launchd-managed agent
        keeps running.

        Raises:
            MacAgentLaunchdNotInstalled: token/handshake missing, PID
                dead, handshake stale, or Health RPC failed.
        """
        if platform.system() != "Darwin":
            raise MacAgentLaunchdNotInstalled(
                "LaunchAgent flow only applies on macOS."
            )

        token_file = _launchd_token_file()
        handshake_file = _launchd_handshake_file()
        if not token_file.is_file():
            raise MacAgentLaunchdNotInstalled(
                f"missing {token_file} — run tools/mac-agent/install-launchagent.sh"
            )
        if not handshake_file.is_file():
            raise MacAgentLaunchdNotInstalled(
                f"missing {handshake_file} — agent never wrote a handshake; "
                f"check `launchctl print gui/$(id -u)/{LAUNCHD_LABEL}`"
            )

        # A stale handshake usually means the laptop slept across a
        # boot, the agent crashed and the file lingered, or someone
        # uninstalled without cleaning state. Treat it as "not
        # installed" so callers fall back to a fresh spawn.
        age = time.time() - handshake_file.stat().st_mtime
        if age > handshake_max_age_seconds:
            raise MacAgentLaunchdNotInstalled(
                f"handshake at {handshake_file} is {age:.0f}s old "
                f"(> {handshake_max_age_seconds:.0f}s threshold)"
            )

        try:
            token = token_file.read_text().strip()
        except OSError as exc:
            raise MacAgentLaunchdNotInstalled(
                f"cannot read {token_file}: {exc}"
            ) from exc
        if not token:
            raise MacAgentLaunchdNotInstalled(f"empty token at {token_file}")

        try:
            payload = json.loads(handshake_file.read_text())
        except (OSError, json.JSONDecodeError) as exc:
            raise MacAgentLaunchdNotInstalled(
                f"bad handshake {handshake_file}: {exc}"
            ) from exc

        address = payload.get("listening")
        pid = payload.get("pid")
        if not isinstance(address, str) or not address:
            raise MacAgentLaunchdNotInstalled(
                f"no 'listening' field in {handshake_file}: {payload!r}"
            )

        # `kill -0` is the canonical "is this PID still alive" probe:
        # signal 0 isn't delivered, only the deliverability check
        # runs. ProcessLookupError → the PID is reaped, so the
        # handshake is from a previous (dead) launchd instance and
        # we should fall through to autostart.
        if isinstance(pid, int) and pid > 0:
            try:
                os.kill(pid, 0)
            except ProcessLookupError as exc:
                raise MacAgentLaunchdNotInstalled(
                    f"recorded pid {pid} is not running — launchd hasn't "
                    f"respawned the agent yet, or it was uninstalled"
                ) from exc
            except PermissionError as exc:
                # Different uid owns that pid — handshake is from a
                # different user's install (rare on a single-user mac
                # but possible in CI containers).
                raise MacAgentLaunchdNotInstalled(
                    f"pid {pid} is owned by another user"
                ) from exc

        client = cls(address=address, token=token)
        client._open_channel()
        # Probe with Health so we surface a stale-socket / firewall /
        # token-mismatch failure here, not three layers up inside an
        # adapter where the error is harder to map back to TCC setup.
        try:
            client.health(timeout=health_check_timeout)
        except Exception as exc:
            client.close()
            raise MacAgentLaunchdNotInstalled(
                f"health check failed against {address}: {exc}"
            ) from exc
        return client

    @classmethod
    def connect_or_autostart(
        cls,
        **autostart_kwargs: object,
    ) -> MacAgentClient:
        """Prefer the per-user LaunchAgent; fall back to spawning a child.

        This is the recommended entrypoint for production adapters
        (``macos_app``, ``ide_agent``, ``open_and_poll``). On a
        researcher's mac that has run ``install-launchagent.sh``, this
        returns a connected client without spawning anything — so the
        TCC grant on the .app sticks across runs. If the LaunchAgent
        isn't installed (or is currently broken), it transparently
        falls back to ``autostart`` so a fresh checkout still works
        without any setup.

        Tests should call ``autostart`` directly so each test gets a
        fresh isolated child process.
        """
        if platform.system() == "Darwin":
            try:
                return cls.connect_launchd()
            except MacAgentLaunchdNotInstalled:
                # The fallback is intentionally silent. A noisy log
                # here would fire on every test run on machines that
                # haven't opted into the LaunchAgent. The install
                # script prints its own success message; absence of
                # one is signal enough.
                pass
        return cls.autostart(**autostart_kwargs)  # type: ignore[arg-type]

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
        # Note: launching as a subprocess child of the test process
        # rather than via ``/usr/bin/open -a`` is intentional. The
        # ``open -a`` route attributes TCC to the .app (good for AX
        # reads of other apps) but the LaunchServices-launched
        # background process loses CGEventPost / synthetic-event
        # privileges (bad for keystroke injection from the
        # ``open-and-poll`` adapter). Inheriting the parent's session
        # via Popen is what makes both the IDE-driving keystroke
        # path and the existing handshake work; the cost is that
        # TCC attributes AX reads to the parent (which is why
        # ``test_ax_snapshot_against_finder`` skips on a fresh grant
        # against a freshly-built adhoc-signed binary).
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

    def inject_keystrokes(
        self,
        text: str,
        *,
        submit: bool = False,
        submit_with_command: bool = False,
        open_chord: str | None = None,
        post_chord_delay_seconds: float = 1.0,
        focus_bundle_id: str | None = None,
        timeout: float = 15.0,
    ) -> mac_agent_pb2.InjectKeystrokesResponse:
        """Inject keystrokes via the mac-agent's ``KeystrokeInjector``.

        ``open_chord`` (optional, e.g. ``"cmd+i"``) — sent before
        typing ``text``. Used to focus a target panel (Cursor's
        Composer, Antigravity's Agent, etc.). Delivered via the
        same CGEvent path as the rest of the keystrokes, so only
        the Accessibility TCC grant is required — no Automation.

        ``focus_bundle_id`` (optional, e.g. ``"com.todesktop.230313mzl4w4u92"``)
        — if set, the agent calls ``NSRunningApplication.activate``
        on that app before any keystroke goes out. Use when you
        launched the IDE in a new background window (``cursor -n``)
        and need deterministic focus on it.
        """
        key_code, modifier_mask = _parse_chord(open_chord) if open_chord else (0, 0)
        request = mac_agent_pb2.InjectKeystrokesRequest(
            text=text,
            submit=submit,
            submit_with_command=submit_with_command,
            open_chord_key_code=key_code,
            open_chord_modifiers=modifier_mask,
            post_chord_delay_seconds=post_chord_delay_seconds,
            focus_bundle_id=focus_bundle_id or "",
        )
        return self._stub.InjectKeystrokes(
            request, metadata=self._metadata(), timeout=timeout
        )

    def inject_mouse_click(
        self,
        *,
        x: int,
        y: int,
        button: str = "left",
        double_click: bool = False,
        timeout: float = 15.0,
    ) -> mac_agent_pb2.InjectMouseResponse:
        """Move the cursor to (x, y) and synthesise a mouse click via CGEvent."""
        req = mac_agent_pb2.InjectMouseRequest(
            click=mac_agent_pb2.InjectMouseRequest.Click(
                x=x, y=y, button=button, double_click=double_click
            )
        )
        return self._stub.InjectMouse(req, metadata=self._metadata(), timeout=timeout)

    def inject_mouse_move(
        self,
        *,
        x: int,
        y: int,
        timeout: float = 15.0,
    ) -> mac_agent_pb2.InjectMouseResponse:
        """Move the cursor to (x, y) without clicking."""
        req = mac_agent_pb2.InjectMouseRequest(
            move=mac_agent_pb2.InjectMouseRequest.Move(x=x, y=y)
        )
        return self._stub.InjectMouse(req, metadata=self._metadata(), timeout=timeout)

    def inject_mouse_drag(
        self,
        *,
        from_x: int,
        from_y: int,
        to_x: int,
        to_y: int,
        button: str = "left",
        timeout: float = 15.0,
    ) -> mac_agent_pb2.InjectMouseResponse:
        """Press the mouse button at (from_x, from_y), drag to (to_x, to_y), release."""
        req = mac_agent_pb2.InjectMouseRequest(
            drag=mac_agent_pb2.InjectMouseRequest.Drag(
                from_x=from_x, from_y=from_y, to_x=to_x, to_y=to_y, button=button
            )
        )
        return self._stub.InjectMouse(req, metadata=self._metadata(), timeout=timeout)

    def inject_mouse_scroll(
        self,
        *,
        x: int,
        y: int,
        dx: int,
        dy: int,
        timeout: float = 15.0,
    ) -> mac_agent_pb2.InjectMouseResponse:
        """Post a scroll wheel event at (x, y) with the given (dx, dy) delta."""
        req = mac_agent_pb2.InjectMouseRequest(
            scroll=mac_agent_pb2.InjectMouseRequest.Scroll(x=x, y=y, dx=dx, dy=dy)
        )
        return self._stub.InjectMouse(req, metadata=self._metadata(), timeout=timeout)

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




# ---------------------------------------------------------------------------
# Chord → (virtual-key, modifier-mask) mapping
# ---------------------------------------------------------------------------

_VIRTUAL_KEY_CODES: dict[str, int] = {
    "a": 0, "b": 11, "c": 8, "d": 2, "e": 14, "f": 3, "g": 5, "h": 4,
    "i": 34, "j": 38, "k": 40, "l": 37, "m": 46, "n": 45, "o": 31,
    "p": 35, "q": 12, "r": 15, "s": 1, "t": 17, "u": 32, "v": 9,
    "w": 13, "x": 7, "y": 16, "z": 6,
    "return": 36, "enter": 36, "space": 49, "tab": 48, "escape": 53,
    "0": 29, "1": 18, "2": 19, "3": 20, "4": 21, "5": 23,
    "6": 22, "7": 26, "8": 28, "9": 25,
}

# Wire format: lowest-bit command, then shift, ctrl, option.
# Must stay in sync with KeystrokeInjector.swift :: flagsFor(mask:).
_MOD_BITS: dict[str, int] = {
    "cmd": 0x1, "command": 0x1,
    "shift": 0x2,
    "ctrl": 0x4, "control": 0x4,
    "opt": 0x8, "option": 0x8, "alt": 0x8,
}


def _parse_chord(chord: str) -> tuple[int, int]:
    """Parse a human chord like ``cmd+shift+l`` into the (key_code,
    modifier_mask) pair the mac-agent expects. Raises ``ValueError``
    on unknown keys / modifiers so the caller gets a clear error
    rather than a silently-dropped chord."""
    parts = [p.strip().lower() for p in chord.split("+") if p.strip()]
    if not parts:
        raise ValueError(f"empty chord: {chord!r}")
    key_name = parts[-1]
    key_code = _VIRTUAL_KEY_CODES.get(key_name)
    if key_code is None:
        raise ValueError(f"unknown key in chord {chord!r}: {key_name!r}")
    mask = 0
    for mod in parts[:-1]:
        bit = _MOD_BITS.get(mod)
        if bit is None:
            raise ValueError(f"unknown modifier in chord {chord!r}: {mod!r}")
        mask |= bit
    return key_code, mask
