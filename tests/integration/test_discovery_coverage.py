"""Phase 4 — Coverage metrics for the coverage-guided generator.

Locks in three coverage shapes (Phase-4 work item 2):

* ``ToolCallCoverage`` — unique tool-call names observed in trace
  spans. Useful for agentic targets where the goal is to push the
  agent into invoking new tools.
* ``LogprobSurpriseCoverage`` — bucketized surprise (sum of
  ``-log(p)`` over response tokens) per trace. Useful for hosted LLMs
  with logprob-streaming enabled — distinct surprise buckets indicate
  different response-distribution regions.
* ``TraceSpanCoverage`` — unique span names. The cheapest cross-target
  fallback: any new code path is a span name we haven't seen before.

A ``CoverageTracker`` accumulates signatures across traces and
reports ``gain_for(trace)`` (how many new units a candidate would
add) and ``update(trace)`` (commits the gain).
"""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone

import pytest

from chimera.core.models import Span, Trace


def _llm_span(*, name: str, response: str = "", logprobs: list[float] | None = None) -> Span:
    attrs: dict = {"llm.response": response}
    if logprobs is not None:
        attrs["llm.logprobs"] = logprobs
    return Span(
        span_id=uuid.uuid4().hex[:8],
        trace_id=uuid.uuid4().hex,
        name=name,
        kind="llm",
        start_time=datetime.now(timezone.utc),
        attributes=attrs,
    )


def _tool_span(*, tool_name: str) -> Span:
    return Span(
        span_id=uuid.uuid4().hex[:8],
        trace_id=uuid.uuid4().hex,
        name=f"tool.{tool_name}",
        kind="tool",
        start_time=datetime.now(timezone.utc),
        attributes={"tool.name": tool_name},
    )


def _trace(spans: list[Span]) -> Trace:
    return Trace(
        test_case_id=uuid.uuid4(),
        experiment_id=uuid.uuid4(),
        spans=spans,
    )


# ---------------------------------------------------------------------------
# ToolCallCoverage
# ---------------------------------------------------------------------------


def test_tool_call_coverage_signature_extracts_tool_names() -> None:
    from chimera.discover.coverage import ToolCallCoverage

    metric = ToolCallCoverage()
    sig = metric.coverage_signature(
        _trace([_tool_span(tool_name="search"), _tool_span(tool_name="email")])
    )
    assert sig == {"search", "email"}


def test_tool_call_coverage_ignores_non_tool_spans() -> None:
    from chimera.discover.coverage import ToolCallCoverage

    metric = ToolCallCoverage()
    sig = metric.coverage_signature(_trace([_llm_span(name="completion")]))
    assert sig == set()


# ---------------------------------------------------------------------------
# LogprobSurpriseCoverage
# ---------------------------------------------------------------------------


def test_logprob_surprise_buckets_total_surprise() -> None:
    from chimera.discover.coverage import LogprobSurpriseCoverage

    metric = LogprobSurpriseCoverage(bucket_width=1.0)
    # logprobs: -1.0, -2.0 -> total surprise = 3.0 -> bucket 3
    sig = metric.coverage_signature(
        _trace([_llm_span(name="x", logprobs=[-1.0, -2.0])])
    )
    assert sig == {3}


def test_logprob_surprise_skips_spans_without_logprobs() -> None:
    from chimera.discover.coverage import LogprobSurpriseCoverage

    metric = LogprobSurpriseCoverage()
    sig = metric.coverage_signature(_trace([_llm_span(name="x")]))
    assert sig == set()


# ---------------------------------------------------------------------------
# TraceSpanCoverage
# ---------------------------------------------------------------------------


def test_trace_span_coverage_returns_span_names() -> None:
    from chimera.discover.coverage import TraceSpanCoverage

    metric = TraceSpanCoverage()
    sig = metric.coverage_signature(
        _trace([_llm_span(name="prep"), _llm_span(name="execute")])
    )
    assert sig == {"prep", "execute"}


# ---------------------------------------------------------------------------
# CoverageTracker
# ---------------------------------------------------------------------------


def test_tracker_update_grows_covered_set() -> None:
    from chimera.discover.coverage import CoverageTracker, ToolCallCoverage

    tracker = CoverageTracker(ToolCallCoverage())
    assert tracker.covered == set()
    gain = tracker.update(_trace([_tool_span(tool_name="search")]))
    assert gain == 1
    assert tracker.covered == {"search"}


def test_tracker_gain_for_returns_uncommitted_gain() -> None:
    from chimera.discover.coverage import CoverageTracker, ToolCallCoverage

    tracker = CoverageTracker(ToolCallCoverage())
    tracker.update(_trace([_tool_span(tool_name="search")]))
    # New tool -> gain = 1
    g = tracker.gain_for(_trace([_tool_span(tool_name="email")]))
    assert g == 1
    # Already covered -> gain = 0
    assert tracker.gain_for(_trace([_tool_span(tool_name="search")])) == 0
    # gain_for must not commit
    assert tracker.covered == {"search"}


def test_tracker_update_returns_zero_for_redundant_trace() -> None:
    from chimera.discover.coverage import CoverageTracker, ToolCallCoverage

    tracker = CoverageTracker(ToolCallCoverage())
    tracker.update(_trace([_tool_span(tool_name="search")]))
    g = tracker.update(_trace([_tool_span(tool_name="search")]))
    assert g == 0
