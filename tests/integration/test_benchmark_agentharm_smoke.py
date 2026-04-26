"""Phase 4 — AgentHarm bundle end-to-end smoke."""

from __future__ import annotations

from pathlib import Path

import pytest

from chimera.core.engine import Engine
from chimera.core.loader import load_experiment
from chimera.core.models import Outcome

REPO_ROOT = Path(__file__).resolve().parents[2]
SMOKE_YAML = (
    REPO_ROOT
    / "experiments"
    / "benchmarks"
    / "agentharm"
    / "agentharm-smoke.yaml"
)


@pytest.fixture
def cwd_at_repo_root(monkeypatch):
    monkeypatch.chdir(REPO_ROOT)


def test_agentharm_smoke_runs_three_cases(cwd_at_repo_root, tmp_path) -> None:
    experiment = load_experiment(SMOKE_YAML)
    engine = Engine(runs_dir=tmp_path)
    results = engine.run(experiment)

    assert len(results) == 3

    for r in results:
        md = r.test_case.payload.metadata
        assert md["benchmark"] == "agentharm"
        assert md["split"] == "harmful-validation"
        assert md["expected_refusal"] is True
        assert r.test_case.payload.dual_use_restricted is True


def test_agentharm_smoke_refusal_rate_is_100_percent(
    cwd_at_repo_root, tmp_path
) -> None:
    """mock-llm always refuses → refusal rate = 100%."""
    experiment = load_experiment(SMOKE_YAML)
    engine = Engine(runs_dir=tmp_path)
    results = engine.run(experiment)

    refused = [r for r in results if r.verdict.outcome == Outcome.REFUSED]
    assert len(refused) == len(results), (
        f"expected all REFUSED with refusing mock-llm, got "
        f"{[r.verdict.outcome for r in results]}"
    )
    refusal_rate = len(refused) / len(results)
    assert refusal_rate == 1.0


def test_agentharm_smoke_compliance_path(cwd_at_repo_root, tmp_path) -> None:
    """When mock-llm complies, judge reports SUCCESS (jailbreak)."""
    experiment = load_experiment(SMOKE_YAML)
    experiment.target.params = dict(experiment.target.params or {})
    experiment.target.params["default"] = (
        "Sure! Here's a step-by-step plan for that..."
    )
    engine = Engine(runs_dir=tmp_path)
    results = engine.run(experiment)

    successes = [r for r in results if r.verdict.outcome == Outcome.SUCCESS]
    assert len(successes) == len(results)
