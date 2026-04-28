"""CHIMERA telemetry: OpenTelemetry bridge + SQLite trace store.

Real OTel spans run alongside the in-memory TraceBuilder dict list, and
every materialized Trace is persisted into a SQLite database keyed by
trace_id. Schema is versioned via PRAGMA user_version (v1).
"""
