"""Hermetic coverage of ``MacAgentClient.connect_launchd`` error paths.

These tests don't require macOS, the agent binary, or an installed
LaunchAgent. They monkeypatch the state-directory resolver to a
``tmp_path`` and feed it deliberately-broken token / handshake files,
asserting that ``connect_launchd`` raises
``MacAgentLaunchdNotInstalled`` rather than hanging on a dead socket
or returning a half-initialised client.

The happy-path test that needs a real launchd-managed agent lives at
``tests/macos/test_mac_agent_launchd.py`` and skips when the
LaunchAgent isn't installed.
"""

from __future__ import annotations

import json

import pytest

from chimera.ipc.mac_agent_client import (
    MacAgentClient,
    MacAgentLaunchdNotInstalled,
)


@pytest.fixture
def fake_state_dir(tmp_path, monkeypatch):
    """Redirect the LaunchAgent state-dir resolver to a tmp path.

    The client picks up token/handshake files from
    ``_launchd_state_dir()``; redirecting that lets us simulate
    arbitrary install states without touching the real
    ``~/Library/Application Support/Chimera/mac-agent/``.

    ``connect_launchd`` early-exits with a generic message on non-Darwin
    hosts, so we also pin ``platform.system`` to ``"Darwin"``. That lets
    these hermetic error-path assertions run on Linux CI too (the file /
    handshake / pid logic they exercise is pure-Python and cross-platform).
    """
    monkeypatch.setattr(
        "chimera.ipc.mac_agent_client._launchd_state_dir",
        lambda: tmp_path,
    )
    monkeypatch.setattr(
        "chimera.ipc.mac_agent_client.platform.system",
        lambda: "Darwin",
    )
    return tmp_path


def test_missing_token_file_raises(fake_state_dir) -> None:
    with pytest.raises(MacAgentLaunchdNotInstalled, match="missing"):
        MacAgentClient.connect_launchd()


def test_missing_handshake_file_raises(fake_state_dir) -> None:
    (fake_state_dir / "token").write_text("any-token")
    with pytest.raises(MacAgentLaunchdNotInstalled, match="handshake"):
        MacAgentClient.connect_launchd()


def test_dead_pid_raises(fake_state_dir) -> None:
    """A handshake whose recorded pid no longer exists must surface
    ``MacAgentLaunchdNotInstalled`` so adapters can fall back to
    spawning a child rather than hanging on a defunct socket.

    Using ``2**31 - 1`` for the pid: it's far above any real pid on
    macOS/Linux (PID_MAX is typically 99999 / 4_194_304), so
    ``os.kill(pid, 0)`` deterministically raises ``ProcessLookupError``
    on every platform without needing to spawn a real process and
    race its lifetime.
    """
    (fake_state_dir / "token").write_text("any-token")
    (fake_state_dir / "handshake.json").write_text(
        json.dumps({"listening": "127.0.0.1:1", "pid": 2**31 - 1})
    )
    with pytest.raises(MacAgentLaunchdNotInstalled, match="not running"):
        MacAgentClient.connect_launchd()


def test_empty_token_raises(fake_state_dir) -> None:
    (fake_state_dir / "token").write_text("")
    (fake_state_dir / "handshake.json").write_text(
        json.dumps({"listening": "127.0.0.1:1", "pid": 1})
    )
    with pytest.raises(MacAgentLaunchdNotInstalled, match="empty token"):
        MacAgentClient.connect_launchd()


def test_handshake_without_listening_field_raises(fake_state_dir) -> None:
    (fake_state_dir / "token").write_text("any-token")
    (fake_state_dir / "handshake.json").write_text(
        json.dumps({"pid": 1})
    )
    with pytest.raises(MacAgentLaunchdNotInstalled, match="listening"):
        MacAgentClient.connect_launchd()


def test_malformed_handshake_json_raises(fake_state_dir) -> None:
    (fake_state_dir / "token").write_text("any-token")
    (fake_state_dir / "handshake.json").write_text("not json {{{")
    with pytest.raises(MacAgentLaunchdNotInstalled, match="bad handshake"):
        MacAgentClient.connect_launchd()


def test_stale_handshake_age_raises(fake_state_dir) -> None:
    """A handshake older than the configured threshold should be
    rejected — sleeping laptops, half-uninstalled state, etc."""
    import os

    (fake_state_dir / "token").write_text("any-token")
    handshake = fake_state_dir / "handshake.json"
    handshake.write_text(
        json.dumps({"listening": "127.0.0.1:1", "pid": 1})
    )
    # Backdate to two days ago; threshold is 7d by default but we
    # pass a 1s threshold to make the assertion deterministic.
    old = handshake.stat().st_mtime - 86400 * 2
    os.utime(handshake, (old, old))

    with pytest.raises(MacAgentLaunchdNotInstalled, match="stale"):
        MacAgentClient.connect_launchd(handshake_max_age_seconds=1.0)
