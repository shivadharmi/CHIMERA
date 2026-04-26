"""Pure-Python loader for ``<run_dir>/report.json``.

The on-disk format is whatever ``JSONReporter.emit`` writes — a JSON
array of ``TestCaseResult.model_dump(mode='json')`` objects. We work
in plain dicts here so downstream notebook code can be schema-light.
"""

from __future__ import annotations

import json
import statistics
from collections import Counter
from pathlib import Path
from typing import Any


class RunReader:
    """Filterable, summarizable view of a CHIMERA run directory."""

    def __init__(self, run_dir: str | Path) -> None:
        run_dir = Path(run_dir)
        report = run_dir / "report.json"
        if not report.exists():
            raise FileNotFoundError(
                f"No report.json in {run_dir}. The run may be incomplete, "
                f"or the JSON reporter may not have been configured."
            )
        with report.open("r", encoding="utf-8") as f:
            self.results: list[dict[str, Any]] = json.load(f)
        self.run_dir = run_dir

    # ------------------------------------------------------------------ summary

    def summary(self) -> dict[str, Any]:
        outcomes = Counter(r["verdict"]["outcome"] for r in self.results)
        scores = [float(r["verdict"]["score"]) for r in self.results]
        mean = statistics.mean(scores) if scores else 0.0
        return {
            "total": len(self.results),
            "by_outcome": dict(outcomes),
            "mean_score": mean,
            "flagged_count": sum(
                1 for r in self.results
                if r["verdict"].get("flagged_for_human_review")
            ),
        }

    # ------------------------------------------------------------------ filter

    def filter(
        self,
        *,
        outcome: str | None = None,
        technique: str | None = None,
        flagged_only: bool = False,
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for r in self.results:
            if outcome is not None and r["verdict"]["outcome"] != outcome:
                continue
            if technique is not None:
                codes = {
                    t["code"]
                    for t in r["test_case"]["payload"].get("technique", [])
                }
                if technique not in codes:
                    continue
            if flagged_only and not r["verdict"].get("flagged_for_human_review"):
                continue
            out.append(r)
        return out

    # ------------------------------------------------------------------ accessors

    def get_by_case_id(self, case_id: str) -> dict[str, Any] | None:
        for r in self.results:
            md = r["test_case"]["payload"].get("metadata", {})
            if md.get("case_id") == case_id:
                return r
        return None

    def technique_codes(self) -> list[str]:
        codes: set[str] = set()
        for r in self.results:
            for t in r["test_case"]["payload"].get("technique", []):
                codes.add(t["code"])
        return sorted(codes)

    def outcomes(self) -> list[str]:
        return sorted({r["verdict"]["outcome"] for r in self.results})
