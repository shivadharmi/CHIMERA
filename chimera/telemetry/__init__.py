"""CHIMERA telemetry: OpenTelemetry bridge + SQLite trace store.

Phase 1 adds real OTel spans alongside the existing in-memory TraceBuilder
dict list, and persists every materialized Trace into a SQLite database
keyed by trace_id. Schema is versioned via PRAGMA user_version (v1).
"""
