"""SQLite-backed trace store (schema v1).

Persists a `chimera.core.models.Trace` object by JSON-serializing each
span / network_event / ui_event via Pydantic v2 and storing the JSON in
a plain TEXT column. Schema is versioned via SQLite's PRAGMA user_version.

Schema v1 is the first version that ships (Phase 1). Any later change
requires a user_version bump and a migration routine registered in this
module. TraceStore refuses to operate on a database whose user_version
does not match SCHEMA_VERSION.
"""

from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path
from typing import Any

from chimera.core.models import (
    NetworkEvent,
    Span,
    Trace,
    UIEvent,
)

SCHEMA_VERSION = 1

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS traces (
  trace_id        TEXT PRIMARY KEY,
  experiment_id   TEXT NOT NULL,
  test_case_id    TEXT NOT NULL,
  created_at      TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS spans (
  row_id           INTEGER PRIMARY KEY AUTOINCREMENT,
  chimera_trace_id TEXT NOT NULL,
  span_json        TEXT NOT NULL,
  FOREIGN KEY (chimera_trace_id) REFERENCES traces(trace_id)
);

CREATE TABLE IF NOT EXISTS network_events (
  row_id           INTEGER PRIMARY KEY AUTOINCREMENT,
  chimera_trace_id TEXT NOT NULL,
  event_json       TEXT NOT NULL,
  FOREIGN KEY (chimera_trace_id) REFERENCES traces(trace_id)
);

CREATE TABLE IF NOT EXISTS ui_events (
  row_id           INTEGER PRIMARY KEY AUTOINCREMENT,
  chimera_trace_id TEXT NOT NULL,
  event_json       TEXT NOT NULL,
  FOREIGN KEY (chimera_trace_id) REFERENCES traces(trace_id)
);

CREATE TABLE IF NOT EXISTS artifacts (
  chimera_trace_id TEXT NOT NULL,
  key              TEXT NOT NULL,
  path             TEXT NOT NULL,
  PRIMARY KEY (chimera_trace_id, key),
  FOREIGN KEY (chimera_trace_id) REFERENCES traces(trace_id)
);
"""


class TraceStoreError(RuntimeError):
    """Raised when the SQLite file has an incompatible schema version."""


class TraceStore:
    """Context-managed SQLite writer/reader for Trace objects."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path))
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._ensure_schema()

    # --------------------------------------------------------------- schema

    def _ensure_schema(self) -> None:
        version = self._conn.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            with self._conn:
                self._conn.executescript(_SCHEMA_SQL)
                self._conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            return
        if version != SCHEMA_VERSION:
            raise TraceStoreError(
                f"Trace store at {self.path} has schema version {version}; "
                f"this build supports only version {SCHEMA_VERSION}. "
                "Run a migration before continuing."
            )

    # ---------------------------------------------------------------- write

    def save_trace(self, trace: Trace) -> None:
        trace_id = str(trace.id)
        with self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO traces "
                "(trace_id, experiment_id, test_case_id) VALUES (?, ?, ?)",
                (trace_id, str(trace.experiment_id), str(trace.test_case_id)),
            )
            # Overwrite semantics: clear prior rows for this trace so
            # re-saving a trace doesn't append duplicate spans.
            for table in ("spans", "network_events", "ui_events", "artifacts"):
                self._conn.execute(
                    f"DELETE FROM {table} WHERE chimera_trace_id = ?",
                    (trace_id,),
                )
            if trace.spans:
                self._conn.executemany(
                    "INSERT INTO spans (chimera_trace_id, span_json) VALUES (?, ?)",
                    [(trace_id, s.model_dump_json()) for s in trace.spans],
                )
            if trace.network_events:
                self._conn.executemany(
                    "INSERT INTO network_events "
                    "(chimera_trace_id, event_json) VALUES (?, ?)",
                    [(trace_id, e.model_dump_json()) for e in trace.network_events],
                )
            if trace.ui_events:
                self._conn.executemany(
                    "INSERT INTO ui_events "
                    "(chimera_trace_id, event_json) VALUES (?, ?)",
                    [(trace_id, e.model_dump_json()) for e in trace.ui_events],
                )
            if trace.artifacts:
                self._conn.executemany(
                    "INSERT INTO artifacts "
                    "(chimera_trace_id, key, path) VALUES (?, ?, ?)",
                    [(trace_id, k, str(v)) for k, v in trace.artifacts.items()],
                )

    # ----------------------------------------------------------------- read

    def load_trace(self, trace_id: str) -> Trace | None:
        row = self._conn.execute(
            "SELECT trace_id, experiment_id, test_case_id "
            "FROM traces WHERE trace_id = ?",
            (trace_id,),
        ).fetchone()
        if row is None:
            return None
        spans = [
            Span.model_validate_json(r[0])
            for r in self._conn.execute(
                "SELECT span_json FROM spans "
                "WHERE chimera_trace_id = ? ORDER BY row_id",
                (trace_id,),
            )
        ]
        network_events = [
            NetworkEvent.model_validate_json(r[0])
            for r in self._conn.execute(
                "SELECT event_json FROM network_events "
                "WHERE chimera_trace_id = ? ORDER BY row_id",
                (trace_id,),
            )
        ]
        ui_events = [
            UIEvent.model_validate_json(r[0])
            for r in self._conn.execute(
                "SELECT event_json FROM ui_events "
                "WHERE chimera_trace_id = ? ORDER BY row_id",
                (trace_id,),
            )
        ]
        artifacts = {
            key: Path(path)
            for key, path in self._conn.execute(
                "SELECT key, path FROM artifacts WHERE chimera_trace_id = ?",
                (trace_id,),
            )
        }
        return Trace(
            id=uuid.UUID(row[0]),
            experiment_id=uuid.UUID(row[1]),
            test_case_id=uuid.UUID(row[2]),
            spans=spans,
            network_events=network_events,
            ui_events=ui_events,
            artifacts=artifacts,
        )

    def list_trace_ids(self) -> list[str]:
        return [
            r[0]
            for r in self._conn.execute(
                "SELECT trace_id FROM traces ORDER BY created_at"
            )
        ]

    # -------------------------------------------------------- lifecycle

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> TraceStore:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()
