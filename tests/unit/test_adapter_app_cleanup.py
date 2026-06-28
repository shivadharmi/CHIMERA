"""Owned-only app cleanup wired into the launching adapters' teardown.

These exercise only the teardown path with a fake mac-agent client / patched
runner — no real apps, so they run on any OS.
"""

from __future__ import annotations

import pytest


class FakeResp:
    def __init__(self, stdout: str = "") -> None:
        self.stdout = stdout
        self.exit_code = 0


class FakeClient:
    """Records AppleScript sources; returns a configurable stdout."""

    def __init__(self, stdout: str = "") -> None:
        self.scripts: list[str] = []
        self._stdout = stdout
        self.closed = False

    def run_applescript(self, source, timeout_seconds=10, **_kw):
        self.scripts.append(source)
        return FakeResp(self._stdout)

    def close(self):
        self.closed = True


# ---------------------------------------------------------------- macos-app


def test_macos_app_teardown_quits_only_when_launched():
    from chimera.adapters.macos_app import MacOSAppAdapter

    adapter = MacOSAppAdapter()
    client = FakeClient()
    adapter._client = client
    adapter._owns_client = True
    adapter._launched_bundle_id = "com.example.App"  # we launched it
    adapter.teardown()
    assert any("to quit" in s for s in client.scripts)
    assert client.closed is True


def test_macos_app_teardown_no_quit_when_not_launched():
    from chimera.adapters.macos_app import MacOSAppAdapter

    adapter = MacOSAppAdapter()
    client = FakeClient()
    adapter._client = client
    adapter._owns_client = True
    adapter._launched_bundle_id = None  # app was already running / never launched
    adapter.teardown()
    assert not any("to quit" in s for s in client.scripts)


def test_macos_app_teardown_respects_keep_apps(monkeypatch):
    from chimera.adapters.macos_app import MacOSAppAdapter

    monkeypatch.setenv("CHIMERA_KEEP_APPS", "1")
    adapter = MacOSAppAdapter()
    client = FakeClient()
    adapter._client = client
    adapter._launched_bundle_id = "com.example.App"
    adapter.teardown()
    assert not any("to quit" in s for s in client.scripts)


# ---------------------------------------------------------------- ide-agent


def test_ide_agent_teardown_quits_only_when_launched():
    from chimera.adapters.ide_agent import IDEAgentAdapter

    adapter = IDEAgentAdapter()
    client = FakeClient()
    adapter._client = client
    adapter._owns_client = True
    adapter._launched_bundle_id = "com.todesktop.230313mzl4w4u92"
    adapter.teardown()
    assert any("to quit" in s for s in client.scripts)


def test_ide_agent_teardown_no_quit_when_not_launched():
    from chimera.adapters.ide_agent import IDEAgentAdapter

    adapter = IDEAgentAdapter()
    client = FakeClient()
    adapter._client = client
    adapter._launched_bundle_id = None
    adapter.teardown()
    assert not any("to quit" in s for s in client.scripts)


# ------------------------------------------------------------- open-and-poll


def test_open_and_poll_teardown_quits_only_when_launched(monkeypatch):
    import chimera.adapters.open_and_poll as oap

    quit_calls: list[str] = []
    monkeypatch.setattr(oap, "quit_app", lambda _run, bundle: quit_calls.append(bundle))

    adapter = oap.OpenAndPollAdapter()
    adapter._launched_bundle_id = "com.todesktop.230313mzl4w4u92"
    adapter.teardown()
    assert quit_calls == ["com.todesktop.230313mzl4w4u92"]


def test_open_and_poll_teardown_no_quit_when_not_launched(monkeypatch):
    import chimera.adapters.open_and_poll as oap

    quit_calls: list[str] = []
    monkeypatch.setattr(oap, "quit_app", lambda _run, bundle: quit_calls.append(bundle))

    adapter = oap.OpenAndPollAdapter()
    adapter._launched_bundle_id = None
    adapter.teardown()
    assert quit_calls == []
