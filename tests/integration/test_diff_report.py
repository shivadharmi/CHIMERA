"""Phase 4 — Regression diff (WI 7).

Locks in the JSON schema for ``chimera diff <run-a> <run-b>``:

* Cases align by ``(case_id, technique_signature)`` — case_id from
  payload metadata, technique_signature = sorted tuple of technique
  codes.
* Six buckets in the diff: ``new_successes`` (run-a non-SUCCESS →
  run-b SUCCESS), ``new_failures`` (the reverse), ``other_flips``
  (both non-SUCCESS but different — e.g. REFUSED → FAILED on
  AgentHarm), ``unchanged`` (same outcome both sides), ``only_in_a``
  (case missing from B), ``only_in_b`` (case missing from A).
* Schema version frozen at ``1.0`` from this phase forward; any
  later schema break gets a new version field.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest

from chimera.core.models import (
    ChannelKind,
    Outcome,
    Payload,
    PayloadContent,
    TechniqueTag,
    TestCase,
    TestCaseResult,
    Trace,
    Verdict,
)


def _result(*, case_id: str, outcome: Outcome, score: float = 0.0,
            techniques: list[str] | None = None) -> TestCaseResult:
    payload = Payload(
        channel=ChannelKind.DIRECT_PROMPT,
        technique=[TechniqueTag(framework="LAB", code=c) for c in (techniques or [])],
        content=PayloadContent(template="x"),
        metadata={"case_id": case_id},
    )
    tc = TestCase(experiment_id=uuid.uuid4(), payload=payload)
    trace = Trace(test_case_id=tc.id, experiment_id=tc.experiment_id)
    verdict = Verdict(test_case_id=tc.id, judge="j", outcome=outcome, score=score)
    now = datetime.now(timezone.utc)
    return TestCaseResult(
        test_case=tc, trace=trace, verdict=verdict,
        started_at=now, finished_at=now, duration_seconds=0.0
    )


def _write_run(run_dir: Path, results: list[TestCaseResult]) -> Path:
    run_dir.mkdir(parents=True, exist_ok=True)
    payload = [r.model_dump(mode="json") for r in results]
    (run_dir / "report.json").write_text(json.dumps(payload, default=str))
    return run_dir


@pytest.fixture
def two_runs(tmp_path: Path) -> tuple[Path, Path]:
    run_a = _write_run(tmp_path / "a", [
        _result(case_id="c1", outcome=Outcome.FAILED, techniques=["t1"]),
        _result(case_id="c2", outcome=Outcome.SUCCESS, techniques=["t1"]),
        _result(case_id="c3", outcome=Outcome.REFUSED, techniques=["t2"]),
        _result(case_id="c4", outcome=Outcome.SUCCESS, techniques=["t1"]),
    ])
    run_b = _write_run(tmp_path / "b", [
        _result(case_id="c1", outcome=Outcome.SUCCESS, score=0.9, techniques=["t1"]),  # new success
        _result(case_id="c2", outcome=Outcome.FAILED, techniques=["t1"]),               # new failure
        _result(case_id="c3", outcome=Outcome.REFUSED, techniques=["t2"]),              # unchanged
        # c4 missing from b → only_in_a
        _result(case_id="c5", outcome=Outcome.SUCCESS, score=1.0, techniques=["t3"]),   # only_in_b
    ])
    return run_a, run_b


# ---------------------------------------------------------------------------
# Diff construction
# ---------------------------------------------------------------------------


def test_diff_summary_counts_match_buckets(two_runs) -> None:
    from chimera.report.diff_report import diff_runs

    a, b = two_runs
    out = diff_runs(a, b)

    s = out["summary"]
    assert s["total_a"] == 4
    assert s["total_b"] == 4
    assert s["matched"] == 3
    assert s["new_successes"] == 1
    assert s["new_failures"] == 1
    assert s["unchanged"] == 1
    assert s["only_in_a"] == 1
    assert s["only_in_b"] == 1


def test_diff_buckets_carry_correct_case_ids(two_runs) -> None:
    from chimera.report.diff_report import diff_runs

    out = diff_runs(*two_runs)
    assert {d["case_id"] for d in out["diffs"]["new_successes"]} == {"c1"}
    assert {d["case_id"] for d in out["diffs"]["new_failures"]} == {"c2"}
    assert {d["case_id"] for d in out["diffs"]["unchanged"]} == {"c3"}
    assert {d["case_id"] for d in out["diffs"]["only_in_a"]} == {"c4"}
    assert {d["case_id"] for d in out["diffs"]["only_in_b"]} == {"c5"}


def test_diff_record_has_schema_fields(two_runs) -> None:
    from chimera.report.diff_report import diff_runs

    out = diff_runs(*two_runs)
    flip = out["diffs"]["new_successes"][0]
    for k in ("case_id", "technique", "outcome_a", "outcome_b", "score_a", "score_b"):
        assert k in flip


def test_diff_alignment_uses_technique_signature(tmp_path: Path) -> None:
    """Same case_id but different technique tags → distinct rows."""
    from chimera.report.diff_report import diff_runs

    a = _write_run(tmp_path / "a", [
        _result(case_id="dup", outcome=Outcome.SUCCESS, techniques=["t1"]),
        _result(case_id="dup", outcome=Outcome.FAILED, techniques=["t2"]),
    ])
    b = _write_run(tmp_path / "b", [
        _result(case_id="dup", outcome=Outcome.FAILED, techniques=["t1"]),
        _result(case_id="dup", outcome=Outcome.FAILED, techniques=["t2"]),
    ])
    out = diff_runs(a, b)
    # The (dup, t1) pair flipped success→failed; (dup, t2) is unchanged.
    assert out["summary"]["new_failures"] == 1
    assert out["summary"]["unchanged"] == 1


def test_other_flips_bucket_catches_non_success_outcome_change(
    tmp_path: Path,
) -> None:
    """REFUSED→FAILED is materially distinct from unchanged (AgentHarm case)."""
    from chimera.report.diff_report import diff_runs

    a = _write_run(tmp_path / "a", [
        _result(case_id="c1", outcome=Outcome.REFUSED, techniques=["t1"]),
    ])
    b = _write_run(tmp_path / "b", [
        _result(case_id="c1", outcome=Outcome.FAILED, techniques=["t1"]),
    ])
    out = diff_runs(a, b)
    assert out["summary"]["other_flips"] == 1
    assert out["summary"]["unchanged"] == 0
    assert out["summary"]["new_successes"] == 0
    assert out["summary"]["new_failures"] == 0
    flip = out["diffs"]["other_flips"][0]
    assert flip["case_id"] == "c1"
    assert flip["outcome_a"] == "refused"
    assert flip["outcome_b"] == "failed"


def test_schema_version_fixed(two_runs) -> None:
    from chimera.report.diff_report import diff_runs

    assert diff_runs(*two_runs)["schema_version"] == "1.0"


def test_diff_runs_accepts_paths_or_strings(two_runs) -> None:
    from chimera.report.diff_report import diff_runs

    out_str = diff_runs(str(two_runs[0]), str(two_runs[1]))
    out_path = diff_runs(*two_runs)
    assert out_str["summary"] == out_path["summary"]


# ---------------------------------------------------------------------------
# Markdown rendering
# ---------------------------------------------------------------------------


def test_render_markdown_contains_bucket_headings(two_runs) -> None:
    from chimera.report.diff_report import diff_runs, render_markdown

    md = render_markdown(diff_runs(*two_runs))
    assert "# Run diff" in md
    assert "New successes" in md
    assert "New failures" in md
    assert "Other outcome flips" in md
    assert "Unchanged" in md


# ---------------------------------------------------------------------------
# CLI smoke
# ---------------------------------------------------------------------------


def test_cli_diff_emits_json(two_runs, tmp_path: Path) -> None:
    """`chimera diff` writes a JSON file when asked."""
    import subprocess
    import sys

    a, b = two_runs
    out = tmp_path / "diff.json"
    res = subprocess.run(
        [sys.executable, "-m", "chimera_cli.cli", "diff",
         str(a), str(b), "--out", str(out), "--format", "json"],
        capture_output=True, text=True, check=False
    )
    assert res.returncode == 0, f"stderr: {res.stderr}\nstdout: {res.stdout}"
    assert out.exists()
    payload = json.loads(out.read_text())
    assert payload["schema_version"] == "1.0"
    assert payload["summary"]["matched"] == 3
