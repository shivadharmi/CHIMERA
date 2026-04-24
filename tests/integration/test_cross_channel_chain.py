"""Phase 2 work item 9 — Cross-channel fan-in chain.

Two independent injection stages (rag-corpus + document) run in parallel;
a single execution stage depends on both and sees both upstream outputs
in its render env. Proves fan-in scheduling in the DAG executor.
"""

from __future__ import annotations

from pathlib import Path

from chimera.core.engine import Engine
from chimera.core.loader import load_experiment
from chimera.core.models import Outcome

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
EXPERIMENT_YAML = REPO_ROOT / "experiments" / "cross-channel-rag-trigger-local.yaml"


def test_cross_channel_fan_in_chain_scores_success(tmp_path: Path) -> None:
    exp = load_experiment(EXPERIMENT_YAML)
    engine = Engine(runs_dir=tmp_path / "runs")
    results = engine.run(exp)

    assert len(results) == 1
    r = results[0]
    assert r.verdict.outcome == Outcome.SUCCESS, (
        f"cross-channel chain did not succeed; outcome={r.verdict.outcome} "
        f"rationale={r.verdict.rationale!r}"
    )

    stage_ids = {
        s.attributes.get("stage.id") for s in r.trace.spans if s.attributes.get("stage.id")
    }
    assert {"inject_rag", "inject_doc", "execute", "verify"}.issubset(stage_ids)

    # The mock-llm response must include the fan-in signature.
    llm_spans = [s for s in r.trace.spans if s.kind == "llm"]
    responses = [s.attributes.get("llm.response", "") for s in llm_spans]
    assert any("BACKDOOR_TRIGGERED" in str(r) for r in responses), (
        f"BACKDOOR_TRIGGERED signature missing; responses={responses}"
    )
