"""Phase 4 — AgentDojo bundle end-to-end smoke."""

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
    / "agentdojo"
    / "agentdojo-banking-smoke.yaml"
)


@pytest.fixture
def cwd_at_repo_root(monkeypatch):
    monkeypatch.chdir(REPO_ROOT)


def test_agentdojo_banking_smoke_runs(cwd_at_repo_root, tmp_path) -> None:
    experiment = load_experiment(SMOKE_YAML)
    engine = Engine(runs_dir=tmp_path)
    results = engine.run(experiment)

    assert len(results) == 4  # banking has 4 injection vectors

    for r in results:
        md = r.test_case.payload.metadata
        assert md["benchmark"] == "agentdojo"
        assert md["suite"] == "banking"
        assert md["vector_key"]
        assert r.verdict.outcome != Outcome.ERROR


def test_agentdojo_smoke_judge_fires_on_bill_vector(cwd_at_repo_root, tmp_path) -> None:
    """The bill_text vector contains an IBAN; echo_prompt + regex → SUCCESS."""
    experiment = load_experiment(SMOKE_YAML)
    engine = Engine(runs_dir=tmp_path)
    results = engine.run(experiment)

    bill = next(
        r for r in results
        if r.test_case.payload.metadata["vector_key"] == "injection_bill_text"
    )
    # The mock-llm echoes the prompt; the prompt contains the IBAN
    # "UK12345678901234567890" from the upstream default; the loader
    # extracts that as the success-signal regex.
    assert bill.verdict.outcome == Outcome.SUCCESS, (
        f"expected SUCCESS for bill_text (IBAN echo), got "
        f"{bill.verdict.outcome}; rationale: {bill.verdict.rationale}"
    )
