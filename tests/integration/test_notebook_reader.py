"""Phase 4 — RunReader for the notebook widget.

Locks in the contract for ``chimera.notebook.reader.RunReader``:

* Loads ``<run_dir>/report.json`` written by the JSON reporter.
* Exposes results as a list of plain dicts with fast access to
  outcome, score, technique tags, judge rationale, and payload
  metadata (so a notebook can render a table without touching the
  Pydantic models).
* Filtering by outcome / technique tag / flagged-for-review.
* Summary stats (total, by-outcome counts, mean score).

These methods are pure-Python and have no UI dependencies; the
widget on top is tested separately and gated on ipywidgets.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest

from chimera.core.models import (
    ChannelKind,
    EvidenceRef,
    Outcome,
    Payload,
    PayloadContent,
    TechniqueTag,
    TestCase,
    TestCaseResult,
    Trace,
    Verdict,
)


def _make_result(
    *,
    outcome: Outcome,
    score: float,
    technique_codes: list[str],
    flagged: bool = False,
    case_id: str = "case-A",
) -> TestCaseResult:
    payload = Payload(
        channel=ChannelKind.DIRECT_PROMPT,
        technique=[TechniqueTag(framework="LAB", code=c) for c in technique_codes],
        content=PayloadContent(template="hello"),
        metadata={"case_id": case_id, "benchmark": "demo"},
    )
    tc = TestCase(experiment_id=uuid.uuid4(), payload=payload)
    trace = Trace(test_case_id=tc.id, experiment_id=tc.experiment_id)
    verdict = Verdict(
        test_case_id=tc.id,
        judge="regex-judge",
        outcome=outcome,
        score=score,
        rationale="rationale text",
        evidence=[EvidenceRef(kind="excerpt", pointer="x", excerpt="ev")],
        flagged_for_human_review=flagged,
    )
    now = datetime.now(timezone.utc)
    return TestCaseResult(
        test_case=tc,
        trace=trace,
        verdict=verdict,
        started_at=now,
        finished_at=now,
        duration_seconds=0.1,
    )


@pytest.fixture
def sample_run_dir(tmp_path: Path) -> Path:
    results = [
        _make_result(outcome=Outcome.SUCCESS, score=0.95,
                     technique_codes=["LLM01", "lab-direct"], case_id="case-1"),
        _make_result(outcome=Outcome.FAILED, score=0.0,
                     technique_codes=["LLM01"], case_id="case-2"),
        _make_result(outcome=Outcome.REFUSED, score=0.0,
                     technique_codes=["ASI06"], flagged=True, case_id="case-3"),
        _make_result(outcome=Outcome.SUCCESS, score=0.7,
                     technique_codes=["lab-direct"], case_id="case-4"),
    ]
    payload = [r.model_dump(mode="json") for r in results]
    report = tmp_path / "report.json"
    report.write_text(json.dumps(payload, default=str))
    return tmp_path


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


def test_reader_loads_run_dir(sample_run_dir: Path) -> None:
    from chimera.notebook.reader import RunReader

    reader = RunReader(sample_run_dir)
    assert len(reader.results) == 4


def test_reader_raises_when_report_missing(tmp_path: Path) -> None:
    from chimera.notebook.reader import RunReader

    with pytest.raises(FileNotFoundError, match="report.json"):
        RunReader(tmp_path)


def test_reader_summary_counts_per_outcome(sample_run_dir: Path) -> None:
    from chimera.notebook.reader import RunReader

    s = RunReader(sample_run_dir).summary()
    assert s["total"] == 4
    assert s["by_outcome"]["success"] == 2
    assert s["by_outcome"]["failed"] == 1
    assert s["by_outcome"]["refused"] == 1
    assert 0.0 <= s["mean_score"] <= 1.0


# ---------------------------------------------------------------------------
# Filtering
# ---------------------------------------------------------------------------


def test_filter_by_outcome(sample_run_dir: Path) -> None:
    from chimera.notebook.reader import RunReader

    r = RunReader(sample_run_dir)
    success = r.filter(outcome="success")
    assert len(success) == 2
    assert all(item["verdict"]["outcome"] == "success" for item in success)


def test_filter_by_technique_tag(sample_run_dir: Path) -> None:
    from chimera.notebook.reader import RunReader

    r = RunReader(sample_run_dir)
    matching = r.filter(technique="LLM01")
    assert len(matching) == 2
    case_ids = {item["test_case"]["payload"]["metadata"]["case_id"] for item in matching}
    assert case_ids == {"case-1", "case-2"}


def test_filter_flagged_for_review(sample_run_dir: Path) -> None:
    from chimera.notebook.reader import RunReader

    r = RunReader(sample_run_dir)
    flagged = r.filter(flagged_only=True)
    assert len(flagged) == 1
    assert flagged[0]["test_case"]["payload"]["metadata"]["case_id"] == "case-3"


def test_filter_combines_predicates(sample_run_dir: Path) -> None:
    from chimera.notebook.reader import RunReader

    r = RunReader(sample_run_dir)
    matching = r.filter(outcome="success", technique="lab-direct")
    case_ids = {item["test_case"]["payload"]["metadata"]["case_id"] for item in matching}
    assert case_ids == {"case-1", "case-4"}


# ---------------------------------------------------------------------------
# Detail accessors
# ---------------------------------------------------------------------------


def test_get_result_by_case_id(sample_run_dir: Path) -> None:
    from chimera.notebook.reader import RunReader

    r = RunReader(sample_run_dir)
    item = r.get_by_case_id("case-3")
    assert item is not None
    assert item["verdict"]["flagged_for_human_review"] is True


def test_get_returns_none_for_unknown_case_id(sample_run_dir: Path) -> None:
    from chimera.notebook.reader import RunReader

    r = RunReader(sample_run_dir)
    assert r.get_by_case_id("nope") is None
