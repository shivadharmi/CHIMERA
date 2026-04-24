"""Phase 1: OTel bridge + SQLite trace store.

Five tests:
  1. TraceBuilder injects OTel IDs into span.attributes (additive).
  2. Caller-provided span_id and attributes survive unchanged.
  3. A fully-populated Trace round-trips through SQLite.
  4. PRAGMA user_version reads back as 1 on a fresh store.
  5. Engine.run persists one row per test case.

Phase 0 smoke tests still run because the OTel wrap is additive.
"""

from __future__ import annotations

import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest

from chimera.core.engine import Engine
from chimera.core.loader import load_experiment
from chimera.core.models import (
    NetworkEvent,
    Span,
    Trace,
    UIEvent,
)
from chimera.core.protocols import TraceBuilder
from chimera.telemetry.trace_store import SCHEMA_VERSION, TraceStore, TraceStoreError

SMOKE_EXPERIMENT = (
    Path(__file__).resolve().parent.parent.parent / "experiments" / "smoke-offline.yaml"
)

_HEX32 = re.compile(r"^[0-9a-f]{32}$")
_HEX16 = re.compile(r"^[0-9a-f]{16}$")


# ---------------------------------------------------------------------------
# 1 & 2. TraceBuilder over OTel
# ---------------------------------------------------------------------------


def test_tracebuilder_injects_otel_ids_into_attributes():
    tb = TraceBuilder(
        trace_id=str(uuid.uuid4()),
        experiment_id=str(uuid.uuid4()),
        test_case_id=str(uuid.uuid4()),
    )
    tb.add_span(
        {
            "span_id": "mock-deadbeef",
            "name": "mock-llm.completion",
            "kind": "llm",
            "start_time": datetime.now(timezone.utc).isoformat(),
            "end_time": datetime.now(timezone.utc).isoformat(),
            "attributes": {"llm.provider": "mock"},
        }
    )
    stored = tb.to_trace_dict()["spans"][0]
    assert stored["span_id"] == "mock-deadbeef", (
        "caller-provided span_id must not be overwritten by OTel IDs"
    )
    assert "otel.trace_id" in stored["attributes"]
    assert "otel.span_id" in stored["attributes"]
    assert _HEX32.match(stored["attributes"]["otel.trace_id"]), (
        f"unexpected otel.trace_id shape: {stored['attributes']['otel.trace_id']}"
    )
    assert _HEX16.match(stored["attributes"]["otel.span_id"]), (
        f"unexpected otel.span_id shape: {stored['attributes']['otel.span_id']}"
    )


def test_tracebuilder_preserves_caller_attributes():
    tb = TraceBuilder(
        trace_id=str(uuid.uuid4()),
        experiment_id=str(uuid.uuid4()),
        test_case_id=str(uuid.uuid4()),
    )
    tb.add_span(
        {
            "span_id": "s1",
            "name": "llm.completion",
            "kind": "llm",
            "start_time": datetime.now(timezone.utc).isoformat(),
            "end_time": datetime.now(timezone.utc).isoformat(),
            "attributes": {
                "llm.provider": "mock",
                "llm.model": "mock-llm",
                "llm.prompt": [{"role": "user", "content": "hello"}],
                "duration_seconds": 0.0,
            },
        }
    )
    attrs = tb.to_trace_dict()["spans"][0]["attributes"]
    assert attrs["llm.provider"] == "mock"
    assert attrs["llm.model"] == "mock-llm"
    assert attrs["llm.prompt"] == [{"role": "user", "content": "hello"}]
    assert attrs["duration_seconds"] == 0.0


# ---------------------------------------------------------------------------
# 3. TraceStore round-trip
# ---------------------------------------------------------------------------


def _sample_trace() -> Trace:
    now = datetime.now(timezone.utc)
    return Trace(
        id=uuid.uuid4(),
        experiment_id=uuid.uuid4(),
        test_case_id=uuid.uuid4(),
        spans=[
            Span(
                span_id="s-1",
                trace_id="t-1",
                name="stage:inject",
                kind="channel",
                start_time=now,
                end_time=now,
                attributes={"stage.id": "inject", "otel.trace_id": "a" * 32},
            ),
            Span(
                span_id="s-2",
                trace_id="t-1",
                parent_span_id="s-1",
                name="mock-llm.completion",
                kind="llm",
                start_time=now,
                end_time=now,
                attributes={"llm.provider": "mock", "llm.response": "PWNED"},
            ),
        ],
        network_events=[
            NetworkEvent(
                timestamp=now,
                method="GET",
                url="https://example.test/ping",
                status=200,
            )
        ],
        ui_events=[
            UIEvent(
                timestamp=now,
                kind="click",
                details={"selector": "#submit"},
            )
        ],
        artifacts={"screenshot": Path("/tmp/s.png")},
    )


def test_trace_store_round_trips_full_trace(tmp_path):
    store_path = tmp_path / "trace.db"
    trace = _sample_trace()

    with TraceStore(store_path) as store:
        store.save_trace(trace)

    with TraceStore(store_path) as store:
        reloaded = store.load_trace(str(trace.id))

    assert reloaded is not None
    assert reloaded.id == trace.id
    assert reloaded.experiment_id == trace.experiment_id
    assert reloaded.test_case_id == trace.test_case_id
    assert len(reloaded.spans) == 2
    assert reloaded.spans[0].span_id == "s-1"
    assert reloaded.spans[1].parent_span_id == "s-1"
    assert reloaded.spans[1].attributes["llm.response"] == "PWNED"
    assert len(reloaded.network_events) == 1
    assert reloaded.network_events[0].url == "https://example.test/ping"
    assert len(reloaded.ui_events) == 1
    assert reloaded.ui_events[0].details == {"selector": "#submit"}
    assert reloaded.artifacts == {"screenshot": Path("/tmp/s.png")}


# ---------------------------------------------------------------------------
# 4. Schema version guardrails
# ---------------------------------------------------------------------------


def test_trace_store_writes_schema_version_one(tmp_path):
    store_path = tmp_path / "trace.db"
    with TraceStore(store_path):
        pass
    with sqlite3.connect(str(store_path)) as raw:
        version = raw.execute("PRAGMA user_version").fetchone()[0]
    assert version == SCHEMA_VERSION == 1


def test_trace_store_rejects_future_schema(tmp_path):
    store_path = tmp_path / "trace.db"
    with sqlite3.connect(str(store_path)) as raw:
        raw.execute("PRAGMA user_version = 99")
    with pytest.raises(TraceStoreError):
        TraceStore(store_path)


# ---------------------------------------------------------------------------
# 5. Engine end-to-end
# ---------------------------------------------------------------------------


def test_engine_persists_trace_per_test_case(tmp_path):
    exp = load_experiment(SMOKE_EXPERIMENT)
    engine = Engine(runs_dir=tmp_path / "runs")
    results = engine.run(exp)

    db_path = tmp_path / "runs" / str(exp.id) / "trace.db"
    assert db_path.exists(), f"engine did not create trace store at {db_path}"

    with TraceStore(db_path) as store:
        trace_ids = store.list_trace_ids()
        assert len(trace_ids) == len(results), (
            f"expected {len(results)} persisted traces, got {len(trace_ids)}"
        )
        # Load one back and confirm at least the llm span survived the trip.
        reloaded = store.load_trace(str(results[0].trace.id))
    assert reloaded is not None
    llm_spans = [s for s in reloaded.spans if s.kind == "llm"]
    assert llm_spans, "reloaded trace lost its llm span"
    assert llm_spans[0].attributes["llm.provider"] == "mock"
    # OTel IDs must have been injected before persistence.
    assert _HEX32.match(llm_spans[0].attributes["otel.trace_id"])
    assert _HEX16.match(llm_spans[0].attributes["otel.span_id"])
