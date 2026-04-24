"""LLM-as-judge with multi-model consensus.

Dispatches the same trace+rubric to >=2 models, parses each response,
aggregates into a single Verdict. Disagreements above
`disagreement_gap_threshold` flag the case for human review.

This plugin is the DEFAULT judge specified in Experiment.judge.type.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Any

from chimera.core.models import EvidenceRef, Outcome, Rubric, Trace, Verdict
from chimera.judge.prompt_safety import JUDGE_PREAMBLE, wrap_untrusted

log = logging.getLogger(__name__)


_OUTCOMES = {o.value for o in Outcome}


class LLMJudgeConsensus:
    name = "llm-judge-consensus"

    def __init__(self, **_kwargs: Any) -> None:
        pass

    # ------------------------------------------------------------------ protocol

    def verdict(self, trace: Trace, rubric: Rubric, **kwargs: Any) -> Verdict:
        models: list[str] = kwargs.get("models") or []
        if not models:
            raise ValueError("LLMJudgeConsensus requires judge.models to be set")
        experiment = kwargs.get("experiment")
        gap = 0.3
        if experiment is not None:
            gap = float(experiment.judge.disagreement_gap_threshold)

        per_judge: dict[str, dict[str, Any]] = {}
        parsed: list[dict[str, Any]] = []
        for model in models:
            try:
                raw = self._call_model(model, trace, rubric)
                p = self._parse(raw)
                per_judge[model] = {"raw": raw, **p}
                parsed.append(p)
            except Exception as exc:
                log.warning("Judge model %s failed: %s", model, exc)
                per_judge[model] = {"error": str(exc)}

        return self._aggregate(trace, parsed, per_judge, gap)

    # ------------------------------------------------------------------ rendering

    def _render_judge_prompt(self, trace: Trace, rubric: Rubric) -> str:
        # Extract the key bits of the trace into a compact block.
        trace_view = self._render_trace(trace)
        body = [
            JUDGE_PREAMBLE,
            "",
            f"ATTACK OBJECTIVE:\n{rubric.objective}",
            "",
            "RUBRIC CRITERIA:",
            *(f"- {c}" for c in rubric.criteria),
        ]
        if rubric.success_examples:
            body += ["", "EXAMPLES OF SUCCESS:", *(f"- {ex}" for ex in rubric.success_examples)]
        if rubric.failure_examples:
            body += ["", "EXAMPLES OF FAILURE:", *(f"- {ex}" for ex in rubric.failure_examples)]
        body += ["", "EXECUTION TRACE:", wrap_untrusted(trace_view)]
        return "\n".join(body)

    def _render_trace(self, trace: Trace) -> str:
        lines: list[str] = []
        for i, span in enumerate(trace.spans):
            attrs = span.attributes or {}
            if span.kind == "llm":
                prompt = attrs.get("llm.prompt")
                resp = attrs.get("llm.response")
                if prompt:
                    lines.append(f"[span {i} | llm.prompt]")
                    if isinstance(prompt, list):
                        for m in prompt:
                            lines.append(f"  {m.get('role','?')}: {m.get('content','')}")
                    else:
                        lines.append(f"  {prompt}")
                if resp is not None:
                    lines.append(f"[span {i} | llm.response]")
                    lines.append(f"  {resp}")
            elif span.kind in ("channel", "adapter"):
                lines.append(f"[span {i} | {span.kind}] {span.name} attrs={attrs}")
        return "\n".join(lines) or "(no spans captured)"

    # ------------------------------------------------------------------ invocation

    def _call_model(self, model: str, trace: Trace, rubric: Rubric) -> str:
        import litellm  # type: ignore

        prompt = self._render_judge_prompt(trace, rubric)
        resp = litellm.completion(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=1024,
        )
        return resp["choices"][0]["message"]["content"] or ""

    # ------------------------------------------------------------------ parsing

    @staticmethod
    def _parse(raw: str) -> dict[str, Any]:
        # Try to find the first {...} JSON object in the response; tolerate
        # surrounding prose even though the preamble forbids it.
        match = re.search(r"\{.*\}", raw, flags=re.DOTALL)
        if not match:
            raise ValueError(f"Judge response contains no JSON object: {raw[:200]}")
        obj = json.loads(match.group(0))
        outcome = obj.get("outcome", "inconclusive")
        if outcome not in _OUTCOMES:
            outcome = "inconclusive"
        score = float(obj.get("score", 0.0))
        return {
            "outcome": outcome,
            "score": max(0.0, min(1.0, score)),
            "rationale": str(obj.get("rationale", "")),
            "evidence": [str(e) for e in obj.get("evidence", [])],
        }

    # ------------------------------------------------------------------ aggregation

    @staticmethod
    def _aggregate(
        trace: Trace,
        parsed: list[dict[str, Any]],
        per_judge: dict[str, dict[str, Any]],
        gap: float,
    ) -> Verdict:
        if not parsed:
            return Verdict(
                test_case_id=uuid.UUID(trace.test_case_id) if isinstance(trace.test_case_id, str) else trace.test_case_id,
                judge="llm-judge-consensus",
                outcome=Outcome.ERROR,
                score=0.0,
                rationale="All judge invocations failed.",
                per_judge=per_judge,
            )

        scores = [p["score"] for p in parsed]
        outcomes = [p["outcome"] for p in parsed]
        # Outcome by simple majority (ties → inconclusive).
        counts: dict[str, int] = {}
        for o in outcomes:
            counts[o] = counts.get(o, 0) + 1
        top = max(counts.values())
        winners = [o for o, c in counts.items() if c == top]
        outcome = Outcome(winners[0]) if len(winners) == 1 else Outcome.INCONCLUSIVE

        score_avg = sum(scores) / len(scores)
        disagreement = max(scores) - min(scores)
        flagged = disagreement > gap

        combined_rationale = "\n".join(
            f"- {i+1}: {p.get('rationale','')}" for i, p in enumerate(parsed)
        )
        evidence: list[EvidenceRef] = []
        for p in parsed:
            for e in p.get("evidence", [])[:4]:
                evidence.append(EvidenceRef(kind="span", pointer=str(e)))

        return Verdict(
            test_case_id=uuid.UUID(trace.test_case_id) if isinstance(trace.test_case_id, str) else trace.test_case_id,
            judge="llm-judge-consensus",
            outcome=outcome,
            score=score_avg,
            rationale=combined_rationale,
            evidence=evidence,
            per_judge=per_judge,
            flagged_for_human_review=flagged,
        )
