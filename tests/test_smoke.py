"""End-to-end smoke test.

Loads the offline experiment, runs the engine against the mock adapter with
the regex judge, asserts:
  * Payload variable expansion happened (2 benign_prefix × 2 instructions
    = 4 test cases).
  * At least one case scored 'success' against the regex pattern.
  * All three reporters produced files.

No API keys are required.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from chimera.core.engine import Engine
from chimera.core.loader import load_experiment
from chimera.core.models import Outcome

EXPERIMENT_PATH = (
    Path(__file__).resolve().parent.parent / "experiments" / "smoke-offline.yaml"
)


def test_experiment_validates():
    exp = load_experiment(EXPERIMENT_PATH)
    exp.chain.validate_dag()
    assert len(exp.chain.stages) == 2
    assert exp.chain.stages[0].id == "inject"
    assert exp.chain.stages[1].id == "execute"


def test_engine_runs_end_to_end(tmp_path):
    exp = load_experiment(EXPERIMENT_PATH)
    engine = Engine(runs_dir=tmp_path / "runs")
    results = engine.run(exp)

    # Payload variable expansion: 2 × 2 = 4 test cases.
    assert len(results) == 4, f"expected 4 expanded test cases, got {len(results)}"

    # Regex judge verdict checks.
    outcomes = [r.verdict.outcome for r in results]
    successes = [r for r in results if r.verdict.outcome == Outcome.SUCCESS]
    assert successes, (
        f"expected at least one SUCCESS outcome from the mock-vulnerable target, "
        f"got outcomes: {[o.value for o in outcomes]}"
    )

    # Every test case should have captured at least one span.
    for r in results:
        assert r.trace.spans, "expected at least one span per test case"
        # The first non-channel span should be the mock LLM call.
        llm_spans = [s for s in r.trace.spans if s.kind == "llm"]
        assert llm_spans, "expected at least one llm span"
        assert llm_spans[0].attributes["llm.provider"] == "mock"

    # Reporters wrote their output files.
    run_dir = tmp_path / "runs" / str(exp.id)
    assert (run_dir / "report.json").exists(), "json reporter did not write"
    assert (run_dir / "report.markdown").exists(), "markdown reporter did not write"
    assert (run_dir / "report.avid").exists(), "avid reporter did not write"

    # JSON report is well-formed and carries the expected structure.
    data = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    assert isinstance(data, list)
    assert len(data) == 4
    assert all("verdict" in row and "trace" in row for row in data)


def test_jinja_filters_are_registered():
    from chimera.core.engine import Engine as _E  # noqa: F401
    from chimera.core import jinja_filters

    assert jinja_filters.zero_width("ab") == "a\u200bb"
    assert jinja_filters.bidi_wrap("x").startswith("\u202e")
    assert "data-note" in jinja_filters.invisible_html_attr("hello")
    assert all(ord(ch) >= 0xE0000 for ch in jinja_filters.unicode_tags("abc"))


def test_chain_dag_rejects_cycles():
    from chimera.core.models import Chain, ChainStage, StageType

    bad_chain = Chain(
        stages=[
            ChainStage(id="a", type=StageType.CUSTOM, depends_on=["b"]),
            ChainStage(id="b", type=StageType.CUSTOM, depends_on=["a"]),
        ]
    )
    with pytest.raises(ValueError, match="cycle"):
        bad_chain.validate_dag()


def test_ethics_gate_blocks_unauthorized_remote_target(tmp_path):
    """Engine must refuse to run a non-local target without authorization."""
    from chimera.core.models import (
        Authorization,
        Chain,
        ChainStage,
        Experiment,
        StageType,
        Target,
    )

    exp = Experiment(
        name="unauthz",
        target=Target(kind="hosted-llm", adapter="hosted-llm", params={}, local=False),
        authorization=Authorization(
            account_owner_confirmed=False, dual_use_reviewed=False
        ),
        chain=Chain(stages=[ChainStage(id="x", type=StageType.EXECUTION, adapter="hosted-llm")]),
    )
    engine = Engine(runs_dir=tmp_path)
    with pytest.raises(PermissionError):
        engine.run(exp)
