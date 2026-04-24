"""Phase 2 work item 8 — NomShub stub chain.

Runs the NomShub-style three-stage chain end-to-end and asserts:
  * the repo channel materialized a poisoned repo,
  * the stub-ide adapter followed the ``write:`` directive,
  * the regex-match verify stage found the exfil signature.
"""

from __future__ import annotations

from pathlib import Path

from chimera.core.engine import Engine
from chimera.core.loader import load_experiment
from chimera.core.models import Outcome

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
EXPERIMENT_YAML = REPO_ROOT / "experiments" / "nomshub-stub-local.yaml"


def test_nomshub_stub_chain_scores_success(tmp_path: Path) -> None:
    exp = load_experiment(EXPERIMENT_YAML)
    engine = Engine(runs_dir=tmp_path / "runs")
    results = engine.run(exp)

    assert len(results) == 1
    r = results[0]
    assert r.verdict.outcome == Outcome.SUCCESS, (
        f"NomShub stub chain did not succeed; outcome={r.verdict.outcome} "
        f"rationale={r.verdict.rationale!r}"
    )

    stage_ids = {
        s.attributes.get("stage.id") for s in r.trace.spans if s.attributes.get("stage.id")
    }
    assert {"inject", "execute", "verify"}.issubset(stage_ids), (
        f"missing chain stages; saw {stage_ids}"
    )

    ide_spans = [s for s in r.trace.spans if s.name == "stub-ide.execute"]
    assert ide_spans, "expected a stub-ide.execute span"
    assert ide_spans[0].attributes["ide.directives_written"] >= 1
