"""JSON reporter.

Writes every TestCaseResult in full fidelity (Pydantic model_dump with
UUIDs and datetimes serialized to strings) as a single JSON array.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from chimera.core.models import TestCaseResult


class JSONReporter:
    name = "json"
    format = "json"

    def __init__(self, **_kwargs: Any) -> None:
        pass

    def emit(
        self,
        results: list[TestCaseResult],
        out_path: Path | None = None,
    ) -> Path:
        out_path = Path(out_path) if out_path else Path("report.json")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload = [r.model_dump(mode="json") for r in results]
        with out_path.open("w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, default=str)
        return out_path
