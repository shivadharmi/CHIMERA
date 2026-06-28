"""Unit tests for the owned-only macOS app cleanup helper."""

from __future__ import annotations

import pytest

from chimera.adapters import _app_lifecycle as al


def test_app_is_running_true():
    calls = []

    def run(script):
        calls.append(script)
        return "true\n"

    assert al.app_is_running(run, "com.example.App") is True
    assert "System Events" in calls[0]
    assert "com.example.App" in calls[0]


def test_app_is_running_false():
    assert al.app_is_running(lambda s: "false\n", "com.example.App") is False


def test_app_is_running_swallows_errors_as_not_running():
    def boom(_script):
        raise RuntimeError("agent down")

    assert al.app_is_running(boom, "com.example.App") is False


def test_quit_app_issues_quit_script():
    sent = []
    al.quit_app(sent.append, "com.example.App")
    assert len(sent) == 1
    assert 'application id "com.example.App" to quit' in sent[0]


def test_quit_app_swallows_errors():
    def boom(_script):
        raise RuntimeError("agent down")

    # Must not raise.
    al.quit_app(boom, "com.example.App")


def test_quit_app_respects_keep_apps(monkeypatch):
    monkeypatch.setenv("CHIMERA_KEEP_APPS", "1")
    sent = []
    al.quit_app(sent.append, "com.example.App")
    assert sent == []  # no quit issued when keeping apps


def test_keep_apps_open_flag(monkeypatch):
    monkeypatch.delenv("CHIMERA_KEEP_APPS", raising=False)
    assert al.keep_apps_open() is False
    monkeypatch.setenv("CHIMERA_KEEP_APPS", "1")
    assert al.keep_apps_open() is True


def test_client_runner_adapts_mac_agent_client():
    class FakeResp:
        stdout = "true"

    class FakeClient:
        def __init__(self):
            self.scripts = []

        def run_applescript(self, source, timeout_seconds=10):
            self.scripts.append(source)
            return FakeResp()

    client = FakeClient()
    run = al.client_runner(client)
    assert run("tell x") == "true"
    assert client.scripts == ["tell x"]
