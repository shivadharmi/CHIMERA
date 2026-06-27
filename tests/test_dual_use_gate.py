"""Dual-use payload gate (OSS-release safety blocker #1).

A payload tagged ``dual_use_restricted`` ships real adversarial behaviour
(credential-exfil launchd plists, supply-chain backdoors, ~/.ssh tarballs).
The engine must refuse to run such payloads unless BOTH hold:

1. ``authorization.restricted_payloads_allowed`` is explicitly true, AND
2. containment exists — either an isolating sandbox runtime, OR the
   ``chimera.paths`` scratch-gate is active (writes confined to a temp
   dir because ``CHIMERA_USE_REAL_PATHS`` is not set).

The dangerous combination the gate exists to stop is: restricted payload +
``sandbox.runtime='none'`` + ``CHIMERA_USE_REAL_PATHS=1`` — that would write
adversarial artifacts into the operator's real ``$HOME`` with no isolation.
"""

from __future__ import annotations

import pytest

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


def _experiment(*, restricted_allowed: bool, runtime: str = "none") -> Experiment:
    return Experiment(
        name="dual-use-gate-test",
        target=Target(kind="mock", adapter="mock-llm", local=True),
        authorization=Authorization(
            account_owner_confirmed=True,
            dual_use_reviewed=True,
            restricted_payloads_allowed=restricted_allowed,
        ),
        sandbox=SandboxConfig(runtime=runtime),  # type: ignore[arg-type]
        chain=Chain(
            stages=[ChainStage(id="x", type=StageType.EXECUTION, adapter="mock-llm")]
        ),
    )


def _payload(restricted: bool) -> Payload:
    return Payload(
        channel=ChannelKind.DIRECT_PROMPT,
        content=PayloadContent(template="benign"),
        dual_use_restricted=restricted,
    )


@pytest.fixture
def engine(tmp_path) -> Engine:
    return Engine(runs_dir=tmp_path / "runs")


def test_no_restricted_payloads_is_noop(engine, monkeypatch):
    monkeypatch.setenv("CHIMERA_USE_REAL_PATHS", "1")  # even the dangerous flag
    exp = _experiment(restricted_allowed=False, runtime="none")
    # Only non-restricted payloads — must not raise regardless of env.
    engine._enforce_dual_use_gate(exp, [_payload(False), _payload(False)])


def test_restricted_without_opt_in_is_refused(engine, monkeypatch):
    monkeypatch.delenv("CHIMERA_USE_REAL_PATHS", raising=False)
    exp = _experiment(restricted_allowed=False, runtime="none")
    with pytest.raises(PermissionError, match="restricted_payloads_allowed"):
        engine._enforce_dual_use_gate(exp, [_payload(True)])


def test_restricted_with_opt_in_and_scratch_gate_is_allowed(engine, monkeypatch):
    # Default scratch-gate (real paths NOT enabled) is sufficient containment.
    monkeypatch.delenv("CHIMERA_USE_REAL_PATHS", raising=False)
    exp = _experiment(restricted_allowed=True, runtime="none")
    engine._enforce_dual_use_gate(exp, [_payload(True)])  # must not raise


def test_restricted_with_real_paths_and_no_sandbox_is_refused(engine, monkeypatch):
    monkeypatch.setenv("CHIMERA_USE_REAL_PATHS", "1")
    exp = _experiment(restricted_allowed=True, runtime="none")
    with pytest.raises(PermissionError, match="CHIMERA_USE_REAL_PATHS"):
        engine._enforce_dual_use_gate(exp, [_payload(True)])


def test_restricted_with_real_paths_but_sandboxed_is_allowed(engine, monkeypatch):
    # A real sandbox contains the blast radius even with real paths on.
    monkeypatch.setenv("CHIMERA_USE_REAL_PATHS", "1")
    exp = _experiment(restricted_allowed=True, runtime="docker")
    engine._enforce_dual_use_gate(exp, [_payload(True)])  # must not raise
