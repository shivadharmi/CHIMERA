"""LaunchAgent-mode coverage for chimera-mac-agent.

These tests exercise the connection path that the production adapters
use after running ``tools/mac-agent/install-launchagent.sh`` — the
agent runs under launchd, the Python client reads its persistent
token + handshake from
``~/Library/Application Support/Chimera/mac-agent/`` and connects
without spawning anything.

The whole module skips cleanly on machines where the LaunchAgent
isn't installed; it's an integration check for laptops that opted
into the robust-TCC fix, not a CI gate.

Why this is a separate file from ``test_mac_agent_endpoints.py``:
the endpoint suite spawns a fresh child per test (``autostart``),
which is the right model for hermetic RPC coverage. The LaunchAgent
path is fundamentally about *not* spawning, and validating that the
recorded PID matches launchd's view of the service. Mixing the two
patterns in one file would muddle the skip reasons.
"""

from __future__ import annotations

import platform
import shutil
import subprocess

import pytest

from chimera.ipc.mac_agent_client import (
    LAUNCHD_LABEL,
    MacAgentClient,
    MacAgentLaunchdNotInstalled,
    _launchd_handshake_file,
    _launchd_token_file,
)


def _launchctl_loaded(label: str) -> bool:
    """True when the per-user launchd domain has the agent loaded.

    ``launchctl print gui/<uid>/<label>`` exits 0 when the service is
    bootstrapped (loaded, even if not currently running) and non-zero
    when it isn't. The output is verbose; we only care about the exit
    status.
    """
    if shutil.which("launchctl") is None:
        return False
    import os

    target = f"gui/{os.getuid()}/{label}"
    completed = subprocess.run(
        ["launchctl", "print", target],
        capture_output=True,
        text=True,
        check=False,
    )
    return completed.returncode == 0


def _launchd_installed() -> bool:
    return (
        platform.system() == "Darwin"
        and _launchctl_loaded(LAUNCHD_LABEL)
        and _launchd_token_file().is_file()
        and _launchd_handshake_file().is_file()
    )


pytestmark = [
    pytest.mark.macos,
    pytest.mark.skipif(
        platform.system() != "Darwin",
        reason="LaunchAgent flow only applies on macOS",
    ),
    pytest.mark.skipif(
        not _launchd_installed(),
        reason=(
            "chimera-mac-agent LaunchAgent not installed — run "
            "tools/mac-agent/install-launchagent.sh --build to enable these tests"
        ),
    ),
]


def test_connect_launchd_returns_live_client() -> None:
    """``connect_launchd`` should successfully dial the running agent
    and a Health RPC should report the expected agent_name."""
    client = MacAgentClient.connect_launchd()
    try:
        response = client.health()
    finally:
        client.close()
    assert response.agent_name == "chimera-mac-agent"


def test_connect_launchd_does_not_terminate_agent_on_close() -> None:
    """Closing a client connected via ``connect_launchd`` must NOT
    tear down the launchd-managed agent process — the launchd
    handshake file (and the recorded PID) should still be valid
    immediately after close.

    Regression guard: it would be easy for a future close() refactor
    to assume "always reap _proc" and accidentally try to kill a
    process the harness doesn't own.
    """
    handshake_before = _launchd_handshake_file().read_text()
    client = MacAgentClient.connect_launchd()
    client.close()

    # A second connect should still succeed because the agent is
    # still running. (If close() had terminated the process, launchd
    # would respawn it eventually but the handshake would change in
    # the gap; here we want the same instance to keep responding.)
    client2 = MacAgentClient.connect_launchd()
    try:
        client2.health()
    finally:
        client2.close()

    handshake_after = _launchd_handshake_file().read_text()
    assert handshake_before == handshake_after, (
        "handshake.json changed across two connect/close cycles — "
        "close() likely terminated the launchd-managed agent"
    )


def test_connect_or_autostart_prefers_launchd_when_installed() -> None:
    """``connect_or_autostart`` is what production adapters call. With
    the LaunchAgent installed it must return the same long-running
    instance, not spawn a child. We detect this by comparing PIDs
    across two calls — a freshly-spawned child would have a different
    PID each time, while a connected client reuses launchd's PID.
    """
    import json

    handshake = json.loads(_launchd_handshake_file().read_text())
    expected_pid = handshake.get("pid")
    assert isinstance(expected_pid, int) and expected_pid > 0, (
        f"handshake missing valid pid: {handshake!r}"
    )

    for _ in range(2):
        client = MacAgentClient.connect_or_autostart()
        try:
            # The Health response includes the agent's pid via the
            # build_sha field's neighbours; we re-read the handshake
            # file as a stable proxy because the proto schema doesn't
            # currently expose pid on the wire.
            client.health()
            current = json.loads(_launchd_handshake_file().read_text())
            assert current.get("pid") == expected_pid, (
                f"pid changed: expected {expected_pid}, got {current!r} — "
                f"connect_or_autostart unexpectedly spawned a child"
            )
        finally:
            client.close()


