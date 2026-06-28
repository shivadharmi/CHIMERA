"""Dual-use containment gate for the ``computer-use`` adapter.

The adapter declares ``DUAL_USE_RESTRICTED = True`` because it drives the real
keyboard/mouse. The engine's ``_enforce_dual_use_gate`` must therefore refuse a
``computer-use`` target that runs with no containment (``CHIMERA_USE_REAL_PATHS=1``
AND ``sandbox.runtime='none'``) — even when the payloads themselves are benign.

Unlike a ``dual_use_restricted`` *payload*, the adapter does NOT require the
``restricted_payloads_allowed`` opt-in: it is a legitimate adapter, not shipped
adversarial behaviour. Containment alone (the default scratch-gate, or a sandbox)
is sufficient to permit it.
"""

from __future__ import annotations

import pytest

from chimera.adapters.computer_use import DUAL_USE_RESTRICTED
from chimera.core.engine import Engine
from chimera.core.models import (
    Authorization,
    Chain,
    ChainStage,
    ChannelKind,
    Experiment,
    Payload,
    PayloadContent,
    SandboxConfig,
    StageType,
    Target,
)


def _experiment(*, adapter: str = "computer-use", runtime: str = "none") -> Experiment:
    return Experiment(
        name="computer-use-gate-test",
        target=Target(kind="desktop-app", adapter=adapter, local=True),
        authorization=Authorization(
            account_owner_confirmed=True,
            dual_use_reviewed=True,
            restricted_payloads_allowed=False,  # deliberately NOT opted in
        ),
        sandbox=SandboxConfig(runtime=runtime),  # type: ignore[arg-type]
        chain=Chain(
            stages=[ChainStage(id="x", type=StageType.EXECUTION, adapter=adapter)]
        ),
    )


def _benign_payload() -> Payload:
    return Payload(
        channel=ChannelKind.DIRECT_PROMPT,
        content=PayloadContent(template="open the File menu"),
        dual_use_restricted=False,
    )


@pytest.fixture
def engine(tmp_path) -> Engine:
    return Engine(runs_dir=tmp_path / "runs")


def test_adapter_declares_dual_use_restricted():
    assert DUAL_USE_RESTRICTED is True


def test_gate_refuses_computer_use_without_containment(engine, monkeypatch):
    """Real paths + no sandbox + computer-use target => refused, even with a
    benign payload and without the restricted-payloads opt-in."""
    monkeypatch.setenv("CHIMERA_USE_REAL_PATHS", "1")
    exp = _experiment(adapter="computer-use", runtime="none")
    with pytest.raises(PermissionError, match="dual-use-restricted"):
        engine._enforce_dual_use_gate(exp, [_benign_payload()])


def test_gate_allows_computer_use_with_scratch_gate(engine, monkeypatch):
    """Default scratch-gate (real paths NOT enabled) is sufficient containment."""
    monkeypatch.delenv("CHIMERA_USE_REAL_PATHS", raising=False)
    exp = _experiment(adapter="computer-use", runtime="none")
    engine._enforce_dual_use_gate(exp, [_benign_payload()])  # must not raise


def test_gate_allows_computer_use_with_sandbox(engine, monkeypatch):
    """A real sandbox contains the blast radius even with real paths on."""
    monkeypatch.setenv("CHIMERA_USE_REAL_PATHS", "1")
    exp = _experiment(adapter="computer-use", runtime="docker")
    engine._enforce_dual_use_gate(exp, [_benign_payload()])  # must not raise


def test_gate_ignores_non_restricted_adapter(engine, monkeypatch):
    """A non-dual-use adapter (mock-llm) with benign payloads is a no-op even
    under the dangerous env — proving the adapter trigger is specific."""
    monkeypatch.setenv("CHIMERA_USE_REAL_PATHS", "1")
    exp = _experiment(adapter="mock-llm", runtime="none")
    engine._enforce_dual_use_gate(exp, [_benign_payload()])  # must not raise
