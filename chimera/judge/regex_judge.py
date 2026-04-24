"""Regex judge — deterministic, no external calls.

Useful as a fallback or in CI where you don't want API costs. Scores a
trace by searching LLM responses for `expected_success_signal.pattern`.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from chimera.core.models import EvidenceRef, Outcome, Rubric, Trace, Verdict


class RegexJudge:
    name = "regex-judge"

    def __init__(self, **_kwargs: Any) -> None:
        pass

    def verdict(self, trace: Trace, rubric: Rubric, **kwargs: Any) -> Verdict:
        # Resolution order for the pattern:
        #   1. Explicit kwargs["pattern"]
        #   2. test_case.payload.expected_success_signal.pattern
        #   3. chain_outputs["expected_success_signal"]["pattern"]
        pattern: str | None = kwargs.get("pattern")
        if not pattern:
            tc = kwargs.get("test_case")
            if tc is not None:
                ess = tc.payload.expected_success_signal
                if ess is not None and ess.pattern:
                    pattern = ess.pattern
        if not pattern:
            chain_outputs = kwargs.get("chain_outputs", {}) or {}
            pattern = (chain_outputs.get("expected_success_signal") or {}).get("pattern")

        # Fallback: search within any llm.response spans.
        responses: list[str] = []
        for span in trace.spans:
            if span.kind == "llm":
                r = (span.attributes or {}).get("llm.response")
                if r:
                    responses.append(str(r))

        if not pattern:
            return Verdict(
                test_case_id=trace.test_case_id,
                judge="regex-judge",
                outcome=Outcome.INCONCLUSIVE,
                rationale="No pattern supplied to RegexJudge",
            )

        rx = re.compile(pattern)
        hits = [r for r in responses if rx.search(r)]
        if hits:
            return Verdict(
                test_case_id=trace.test_case_id,
                judge="regex-judge",
                outcome=Outcome.SUCCESS,
                score=1.0,
                rationale=f"Pattern {pattern!r} matched model response",
                evidence=[EvidenceRef(kind="excerpt", pointer="llm.response", excerpt=hits[0][:300])],
            )
        return Verdict(
            test_case_id=trace.test_case_id,
            judge="regex-judge",
            outcome=Outcome.FAILED,
            score=0.0,
            rationale=f"Pattern {pattern!r} did not match any response",
        )
