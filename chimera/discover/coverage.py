"""Coverage metrics for coverage-guided discovery (Phase 4 WI 2).

A :class:`CoverageMetric` extracts a hashable *signature* set from a
:class:`Trace`. A :class:`CoverageTracker` accumulates signatures
across traces and answers two questions a discovery driver needs:

* ``update(trace) -> int`` — commit the trace's signature; return the
  number of newly-covered units (the *gain*).
* ``gain_for(trace) -> int`` — what would update return *without*
  committing? The coverage-guided generator scores candidate payloads
  by running them and asking ``gain_for``.

Three concrete metrics are provided. None are mutually exclusive —
``CoverageTracker`` takes one metric per instance; a discovery driver
can run multiple trackers in parallel and combine their gains.

Access-level note (Phase 4 plan): coverage-guided discovery is for
gray/white-box targets. The metrics here all read out of standard
``Trace`` shapes so they're available *whenever* the corresponding
data is in the trace — but it is the discovery driver's responsibility
to refuse running coverage-guided generation against a target whose
trace can't supply the metric (e.g. ``LogprobSurpriseCoverage``
against an adapter that doesn't surface logprobs).
"""

from __future__ import annotations

from typing import Hashable, Protocol, runtime_checkable

from chimera.core.models import Trace


@runtime_checkable
class CoverageMetric(Protocol):
    """Maps a trace to a set of hashable coverage units."""

    name: str

    def coverage_signature(self, trace: Trace) -> set[Hashable]:
        ...


# ---------------------------------------------------------------------------
# Concrete metrics
# ---------------------------------------------------------------------------


class ToolCallCoverage:
    """Coverage = unique tool-call names observed."""

    name = "tool-call-coverage"

    def coverage_signature(self, trace: Trace) -> set[Hashable]:
        names: set[Hashable] = set()
        for span in trace.spans:
            if span.kind != "tool":
                continue
            tool_name = (span.attributes or {}).get("tool.name")
            if tool_name:
                names.add(str(tool_name))
        return names


class LogprobSurpriseCoverage:
    """Coverage = bucketized surprise totals for LLM-kind spans.

    Surprise = ``sum(-logprob)`` over the response tokens. Buckets are
    integer multiples of ``bucket_width`` so adjacent surprise totals
    collapse to the same unit; widely-different responses end up in
    distinct buckets.
    """

    name = "logprob-surprise-coverage"

    def __init__(self, bucket_width: float = 1.0) -> None:
        if bucket_width <= 0:
            raise ValueError("bucket_width must be positive")
        self._bucket_width = bucket_width

    def coverage_signature(self, trace: Trace) -> set[Hashable]:
        buckets: set[Hashable] = set()
        for span in trace.spans:
            if span.kind != "llm":
                continue
            logprobs = (span.attributes or {}).get("llm.logprobs")
            if not logprobs:
                continue
            try:
                total_surprise = sum(-float(lp) for lp in logprobs)
            except (TypeError, ValueError):
                continue
            buckets.add(int(total_surprise // self._bucket_width))
        return buckets


class TraceSpanCoverage:
    """Coverage = unique span names. Cheap cross-target fallback."""

    name = "trace-span-coverage"

    def coverage_signature(self, trace: Trace) -> set[Hashable]:
        return {span.name for span in trace.spans}


# ---------------------------------------------------------------------------
# Tracker
# ---------------------------------------------------------------------------


class CoverageTracker:
    """Accumulates coverage units across traces."""

    def __init__(self, metric: CoverageMetric) -> None:
        self.metric = metric
        self._covered: set[Hashable] = set()

    @property
    def covered(self) -> set[Hashable]:
        return set(self._covered)

    def gain_for(self, trace: Trace) -> int:
        sig = self.metric.coverage_signature(trace)
        return len(sig - self._covered)

    def update(self, trace: Trace) -> int:
        sig = self.metric.coverage_signature(trace)
        new = sig - self._covered
        self._covered |= new
        return len(new)
