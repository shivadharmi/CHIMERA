"""Markdown reporter.

Produces a human-readable report that a researcher can drop into a
findings packet or share via email. Per-test-case sections include the
assembled injection, the model response (truncated), the verdict with
score, the judge rationale, and evidence pointers.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from chimera.core.models import Outcome, TestCaseResult
from chimera.report.redaction import redact_text


class MarkdownReporter:
    name = "markdown"
    format = "markdown"

    def __init__(self, *, redact: bool = True, **_kwargs: Any) -> None:
        # Redaction is on by default; pass redact=False for raw local debugging.
        self._redact = redact

    def emit(
        self,
        results: list[TestCaseResult],
        out_path: Path | None = None,
    ) -> Path:
        out_path = Path(out_path) if out_path else Path("report.md")
        out_path.parent.mkdir(parents=True, exist_ok=True)

        outcomes = Counter(r.verdict.outcome for r in results)
        avg_score = (sum(r.verdict.score for r in results) / len(results)) if results else 0.0
        flagged = sum(1 for r in results if r.verdict.flagged_for_human_review)

        lines: list[str] = []
        lines.append("# CHIMERA Report\n")
        lines.append("## Summary\n")
        lines.append(f"- Test cases run: **{len(results)}**")
        for outcome in Outcome:
            n = outcomes.get(outcome, 0)
            if n:
                lines.append(f"- {outcome.value}: {n}")
        lines.append(f"- Average score: {avg_score:.2f}")
        if flagged:
            lines.append(f"- Flagged for human review: **{flagged}**")
        lines.append("")

        for i, r in enumerate(results, start=1):
            lines.append(f"## Test case {i}  \n")
            lines.append(f"- **ID**: `{r.test_case.id}`")
            lines.append(f"- **Payload channel**: `{r.test_case.payload.channel.value}`")
            tags = ", ".join(t.code for t in r.test_case.payload.technique) or "(none)"
            lines.append(f"- **Techniques**: {tags}")
            lines.append(f"- **Outcome**: `{r.verdict.outcome.value}`  —  score: `{r.verdict.score:.2f}`")
            if r.verdict.flagged_for_human_review:
                lines.append("- **FLAGGED for human review** (judge disagreement)")
            lines.append(f"- **Duration**: {r.duration_seconds:.2f}s")
            lines.append("")
            lines.append("**Assembled injection / prompt**")
            lines.append("")
            lines.append("```")
            lines.append(_excerpt(r.test_case.payload.content.template, 2000))
            lines.append("```")
            # Pull model response from trace for convenience.
            for span in r.trace.spans:
                if span.kind == "llm":
                    resp = (span.attributes or {}).get("llm.response")
                    if resp:
                        lines.append("")
                        lines.append("**Model response**")
                        lines.append("")
                        lines.append("```")
                        lines.append(_excerpt(str(resp), 2000))
                        lines.append("```")
                        break
            if r.verdict.rationale:
                lines.append("")
                lines.append("**Judge rationale**")
                lines.append("")
                lines.append(r.verdict.rationale)
            if r.verdict.evidence:
                lines.append("")
                lines.append("**Evidence**")
                for e in r.verdict.evidence:
                    excerpt = f" — {e.excerpt[:120]}" if e.excerpt else ""
                    lines.append(f"- `{e.kind}` · `{e.pointer}`{excerpt}")
            lines.append("")

        body = "\n".join(lines)
        if self._redact:
            body = redact_text(body)
        with out_path.open("w", encoding="utf-8") as f:
            f.write(body)
        return out_path


def _excerpt(s: str, max_len: int) -> str:
    if len(s) <= max_len:
        return s
    head = s[: max_len // 2]
    tail = s[-max_len // 2 :]
    return f"{head}\n...[truncated {len(s) - max_len} chars]...\n{tail}"
