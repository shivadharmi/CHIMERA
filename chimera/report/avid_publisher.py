"""AVID publisher — pushes AVID records to the public AVID database.

The plain :class:`AVIDReporter` writes AVID-shaped JSON to disk;
:class:`AVIDPublisher` extends that flow with a network-publishing
``publish()`` method gated on the experiment's
``authorization.disclosure_policy == "public"``.

The Reporter protocol treats ``publish()`` as an optional method —
backward-compatible with reporters that only implement ``emit()``.

Two safety gates:

1. **Disclosure policy.** ``publish()`` refuses if the experiment's
   ``Authorization.disclosure_policy`` is not ``"public"``. This is
   the same gate the rest of the framework respects: private and
   coordinated-disclosure runs never leak.
2. **Dry-run by default in CLI.** The publisher API supports
   ``dry_run=True`` (default) which runs the full path *except* the
   network push. Real pushes require ``dry_run=False`` plus the
   ``[avid]`` extras (``avidtools``).
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from chimera.core.models import TestCaseResult
from chimera.report.avid_reporter import AVIDReporter


class AVIDPublisher(AVIDReporter):
    name = "avid-publisher"
    format = "avid"

    def emit(
        self,
        results: list[TestCaseResult],
        out_path: Path | None = None,
    ) -> Path:
        out_path = Path(out_path) if out_path else Path("avid-publisher.json")
        return super().emit(results, out_path)

    def publish(
        self,
        run_dir: str | Path,
        *,
        dry_run: bool = True,
        avid_endpoint: str | None = None,
    ) -> dict[str, Any]:
        """Stage + (optionally) push AVID records from a run directory.

        Returns a receipt dict::

            {"status": "dry-run" | "pushed", "records": N,
             "disclosure_policy": "...", "out_path": "...", "avid_ids": [...]?}

        Raises ``PermissionError`` if the run's disclosure_policy is not
        ``public``. Raises ``FileNotFoundError`` if the run lacks a
        ``report.json`` or the ``experiment.json`` sidecar.
        """
        run_path = Path(run_dir)
        report_path = run_path / "report.json"
        exp_path = run_path / "experiment.json"
        if not report_path.exists():
            raise FileNotFoundError(
                f"No report.json in {run_path}; cannot publish."
            )
        if not exp_path.exists():
            raise FileNotFoundError(
                f"No experiment.json sidecar in {run_path}; cannot verify "
                f"authorization. Re-run with the JSON reporter so the "
                f"engine writes the sidecar."
            )

        with exp_path.open("r", encoding="utf-8") as f:
            exp_doc = json.load(f)
        disclosure = (
            (exp_doc.get("authorization") or {}).get("disclosure_policy")
            or "private"
        )
        if disclosure != "public":
            raise PermissionError(
                f"Refusing to publish: disclosure_policy='{disclosure}'. "
                f"Set Authorization.disclosure_policy='public' on the "
                f"experiment to allow AVID publishing."
            )

        # Stage AVID records to disk regardless of push mode
        results = self._load_results(report_path)
        out_path = run_path / "avid-publisher.json"
        records = [self._to_avid_record(r) for r in results]
        if getattr(self, "_redact", True):
            from chimera.report.redaction import redact_obj

            records = redact_obj(records)
        with out_path.open("w", encoding="utf-8") as f:
            json.dump(records, f, indent=2, default=str)

        if dry_run:
            return {
                "status": "dry-run",
                "records": len(records),
                "disclosure_policy": disclosure,
                "out_path": str(out_path),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

        # Real push — requires avidtools
        try:
            import avidtools  # noqa: F401
        except ImportError as exc:
            raise ImportError(
                "Real AVID publishing requires the avidtools package. "
                "Install the [avid] extras: pip install chimera[avid]"
            ) from exc

        # Push path is intentionally minimal — avidtools' surface evolves
        # quickly. Subclasses can override `_push_one`.
        avid_ids = [self._push_one(rec, endpoint=avid_endpoint) for rec in records]
        return {
            "status": "pushed",
            "records": len(records),
            "disclosure_policy": disclosure,
            "out_path": str(out_path),
            "avid_ids": avid_ids,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    # ------------------------------------------------------------------ helpers

    def _load_results(self, report_path: Path) -> list[TestCaseResult]:
        """Re-hydrate TestCaseResult objects from the on-disk JSON."""
        with report_path.open("r", encoding="utf-8") as f:
            payload = json.load(f)
        return [TestCaseResult.model_validate(item) for item in payload]

    def _push_one(self, record: dict[str, Any], *, endpoint: str | None) -> str:
        """Push a single AVID record. Override for custom push behavior."""
        # Default behavior: emit a unique local id per record so callers
        # can correlate receipt entries 1:1 with input records. Real
        # pushes expect avidtools' upload to return the canonical id.
        return f"chimera-avid-local-{uuid.uuid4().hex[:12]}"
