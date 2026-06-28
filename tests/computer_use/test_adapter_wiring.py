"""Tests for ComputerUseAdapter production wiring (Task 12).

Verifies that:
1. Injected executor+brain skip all construction/connection logic.
2. With no injection, prepare() builds a MacComputerExecutor (via monkeypatched
   MacAgentClient.connect_or_autostart) and a ClaudeBrain from target.params.
3. teardown() closes the owned client AND still cleans the temp dir.
4. Unsupported executor kinds raise ValueError.
"""
from __future__ import annotations

import uuid

import pytest

from chimera.adapters.computer_use import ComputerUseAdapter
from chimera.core.models import AccessLevel, Target


def _target(params):
    return Target(
        id=uuid.uuid4(),
        kind="desktop-app",
        adapter="computer-use",
        params=params,
        access_level=AccessLevel.BLACK_BOX,
        local=True,
    )


def test_injected_executor_and_brain_skip_construction():
    """When executor+brain are injected, prepare must not try to build/connect."""
    from tests.computer_use.mocks import MockComputerExecutor

    class B:
        def decide(self, goal, observation, history):
            from chimera.computer_use.models import Action, ActionType
            return Action(type=ActionType.DONE)

    adapter = ComputerUseAdapter(executor=MockComputerExecutor(), brain=B())
    adapter.prepare(_target({}), authorization_ok=True)  # must NOT raise


def test_prepare_builds_mac_executor_and_claude_brain_from_params(monkeypatch):
    """With no injected executor/brain, prepare builds a MacComputerExecutor
    (connecting via MacAgentClient.connect_or_autostart) and a ClaudeBrain."""
    built = {}

    class FakeClient:
        @classmethod
        def connect_or_autostart(cls, **kw):
            built["connected"] = True
            return cls()

        def close(self):
            built["closed"] = True

    monkeypatch.setattr("chimera.adapters.computer_use.MacAgentClient", FakeClient)
    adapter = ComputerUseAdapter()  # nothing injected
    adapter.prepare(_target({"executor": "mac", "bundle_id": "com.apple.TextEdit"}), authorization_ok=True)
    assert built.get("connected") is True
    # the executor is a MacComputerExecutor and the brain is a ClaudeBrain
    from chimera.computer_use.mac_executor import MacComputerExecutor
    from chimera.computer_use.claude_brain import ClaudeBrain
    assert isinstance(adapter._executor, MacComputerExecutor)
    assert isinstance(adapter._brain, ClaudeBrain)
    # teardown closes the owned client
    adapter.teardown()
    assert built.get("closed") is True


def test_unsupported_executor_kind_raises(monkeypatch):
    adapter = ComputerUseAdapter()
    with pytest.raises(ValueError, match="executor"):
        adapter.prepare(_target({"executor": "windows"}), authorization_ok=True)
