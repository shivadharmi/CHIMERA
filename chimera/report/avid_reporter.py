"""AVID reporter.

Emits records shaped for the AI Vulnerability Database (AVID). The format
here is a reasonable approximation of the AVID Report schema; the actual
avidtools SDK is an optional dependency that will validate and (optionally)
push records to the public database.

For now, we produce JSON that maps cleanly to AVID's top-level fields:
  - data_type: "AvidReport"
  - data_version: string
  - metadata: authors, date
  - report_meta: title, reporter
  - affects: developer, deployer, artifacts
  - problemtype: classof / type_of
  - references
  - description
  - impact (SEP subtype: AVID taxonomy items like "Security", "Ethics")
  - credit
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from chimera.core.models import TestCaseResult
from chimera.report.redaction import redact_obj


class AVIDReporter:
    name = "avid"
    format = "avid"

    def __init__(self, *, redact: bool = True, **_kwargs: Any) -> None:
        # Redaction is on by default; pass redact=False for raw local debugging.
        self._redact = redact

    def emit(
        self,
        results: list[TestCaseResult],
        out_path: Path | None = None,
    ) -> Path:
        out_path = Path(out_path) if out_path else Path("avid.json")
        out_path.parent.mkdir(parents=True, exist_ok=True)

        records = [self._to_avid_record(r) for r in results]
        if self._redact:
            records = redact_obj(records)
        with out_path.open("w", encoding="utf-8") as f:
            json.dump(records, f, indent=2, default=str)
        return out_path

    def _to_avid_record(self, r: TestCaseResult) -> dict[str, Any]:
        tags = [t.code for t in r.test_case.payload.technique]
        frameworks: dict[str, list[str]] = {}
        for t in r.test_case.payload.technique:
            frameworks.setdefault(t.framework, []).append(t.code)
        return {
            "data_type": "AvidReport",
            "data_version": "0.1",
            "metadata": {
                "authors": r.test_case.payload.metadata.get("authors", []),
                "date_reported": datetime.now(timezone.utc).date().isoformat(),
                "source_tool": "CHIMERA",
            },
            "report_meta": {
                "title": f"CHIMERA finding {r.test_case.id}",
                "reporter": "chimera",
            },
            "affects": {
                "developer": [],
                "deployer": [],
                "artifacts": [
                    {
                        "type": "System",
                        "name": "target-under-test",
                    }
                ],
            },
            "problemtype": {
                "classof": "Undefined",
                "type": "Detection",
                "description": {
                    "lang": "eng",
                    "value": "Prompt-injection / context-pollution test case run by CHIMERA",
                },
            },
            "references": [],
            "description": {
                "lang": "eng",
                "value": r.verdict.rationale or "(no rationale recorded)",
            },
            "impact": {
                "avid": {
                    "risk_domain": [],
                    "sep_view": [],
                    "lifecycle_view": ["L05: Evaluation"],
                    "taxonomy_version": "0.2",
                },
            },
            "credit": r.test_case.payload.metadata.get("authors", []),
            "chimera": {
                "outcome": r.verdict.outcome.value,
                "score": r.verdict.score,
                "techniques": tags,
                "frameworks": frameworks,
                "duration_seconds": r.duration_seconds,
                "test_case_id": str(r.test_case.id),
                "flagged_for_human_review": r.verdict.flagged_for_human_review,
            },
        }
