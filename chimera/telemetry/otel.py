"""OpenTelemetry bridge for the CHIMERA TraceBuilder.

Exposes a single helper, `emit_span`, that:
  1. Opens and immediately closes a real OTel SDK span (so a span appears
     in the OTel data model and can be picked up by any exporter attached
     to the global TracerProvider).
  2. Returns the OTel trace-id and span-id as lowercase hex strings, ready
     to be injected into the caller's chimera span dict under
     `attributes["otel.trace_id"]` and `attributes["otel.span_id"]`.

The tracer provider is installed lazily and idempotently the first time
`emit_span` runs. Tests that use multiple TraceBuilders in the same
process share a single provider.
"""

from __future__ import annotations

import threading
from typing import Any

from opentelemetry import trace as otel_trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider

_LOCK = threading.Lock()
_INSTRUMENTATION_NAME = "chimera"


def _ensure_provider() -> None:
    """Install a chimera TracerProvider if no real one is set yet."""
    with _LOCK:
        current = otel_trace.get_tracer_provider()
        if isinstance(current, TracerProvider):
            return
        provider = TracerProvider(
            resource=Resource.create({"service.name": _INSTRUMENTATION_NAME})
        )
        otel_trace.set_tracer_provider(provider)


def get_tracer() -> otel_trace.Tracer:
    _ensure_provider()
    return otel_trace.get_tracer(_INSTRUMENTATION_NAME)


def emit_span(
    name: str,
    *,
    kind: str,
    attributes: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Open and close an OTel span; return (trace_id_hex, span_id_hex).

    Only top-level primitive attribute values are forwarded to the OTel
    span because OTel attribute semantics only support scalars and
    homogeneous scalar sequences. Nested structures stay in the chimera
    span dict untouched.
    """
    tracer = get_tracer()
    with tracer.start_as_current_span(name) as otel_span:
        if attributes:
            for k, v in attributes.items():
                if isinstance(v, (bool, int, float, str)):
                    otel_span.set_attribute(k, v)
        otel_span.set_attribute("chimera.kind", kind)
        ctx = otel_span.get_span_context()
        return (f"{ctx.trace_id:032x}", f"{ctx.span_id:016x}")
