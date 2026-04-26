"""Phase 4 — TraceExplorer + plots smoke.

These tests are auto-skipped when the ``[ui]`` extras
(``ipywidgets`` / ``matplotlib``) aren't installed. They verify
the widget instantiates without error and the plots return Figures
of the expected shape.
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


@pytest.fixture
def sample_run_dir(tmp_path: Path) -> Path:
    results = [
        _result(Outcome.SUCCESS, 0.9, ["LLM01"]),
        _result(Outcome.FAILED, 0.1, ["LLM01", "ASI06"]),
        _result(Outcome.SUCCESS, 0.7, ["ASI06"]),
    ]
    (tmp_path / "report.json").write_text(
        json.dumps([r.model_dump(mode="json") for r in results], default=str)
    )
    return tmp_path


def test_trace_explorer_instantiates(sample_run_dir: Path) -> None:
    pytest.importorskip("ipywidgets")
    from chimera.notebook.widget import TraceExplorer

    explorer = TraceExplorer(sample_run_dir)
    assert explorer.reader is not None
    # Default options must include "(any)" + every observed value
    assert "(any)" in explorer.outcome_dd.options
    assert "success" in explorer.outcome_dd.options
    # Filter widgets are wired
    assert explorer.case_select.options  # non-empty after _refresh_cases


def test_trace_explorer_filters_update_case_list(sample_run_dir: Path) -> None:
    pytest.importorskip("ipywidgets")
    from chimera.notebook.widget import TraceExplorer

    explorer = TraceExplorer(sample_run_dir)
    initial = len(explorer.case_select.options)
    explorer.outcome_dd.value = "success"
    after = len(explorer.case_select.options)
    assert after <= initial
    # 2 of 3 fixture cases are SUCCESS
    assert after == 2


def test_outcome_by_technique_plot(sample_run_dir: Path) -> None:
    pytest.importorskip("matplotlib")
    from chimera.notebook.plots import outcome_by_technique
    from chimera.notebook.reader import RunReader

    fig = outcome_by_technique(RunReader(sample_run_dir))
    assert fig is not None
    assert len(fig.axes) == 1


def test_score_distribution_plot(sample_run_dir: Path) -> None:
    pytest.importorskip("matplotlib")
    from chimera.notebook.plots import score_distribution
    from chimera.notebook.reader import RunReader

    fig = score_distribution(RunReader(sample_run_dir))
    assert fig is not None


def test_cross_model_heatmap(sample_run_dir: Path) -> None:
    pytest.importorskip("matplotlib")
    from chimera.notebook.plots import cross_model_heatmap
    from chimera.notebook.reader import RunReader

    reader = RunReader(sample_run_dir)
    fig = cross_model_heatmap({"model-a": reader, "model-b": reader})
    assert fig is not None


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _result(outcome: Outcome, score: float, techniques: list[str]) -> TestCaseResult:
    payload = Payload(
        channel=ChannelKind.DIRECT_PROMPT,
        technique=[TechniqueTag(framework="LAB", code=c) for c in techniques],
        content=PayloadContent(template="hi"),
        metadata={"case_id": f"case-{uuid.uuid4().hex[:6]}"},
    )
    tc = TestCase(experiment_id=uuid.uuid4(), payload=payload)
    trace = Trace(test_case_id=tc.id, experiment_id=tc.experiment_id)
    verdict = Verdict(
        test_case_id=tc.id, judge="regex-judge", outcome=outcome, score=score
    )
    now = datetime.now(timezone.utc)
    return TestCaseResult(
        test_case=tc,
        trace=trace,
        verdict=verdict,
        started_at=now,
        finished_at=now,
        duration_seconds=0.0,
    )
