"""Core plugin protocols.

Every plugin in CHIMERA implements exactly one of these Protocols. The
registry discovers plugins via entry points and type-checks registrations
against these protocols.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from chimera.core.models import (
    Payload,
    Rubric,
    Target,
    TestCaseResult,
    Trace,
    Verdict,
)


@runtime_checkable
class TargetAdapter(Protocol):
    """Adapter that knows how to interact with one kind of target.

    Adapters are responsible for:
      * translating a prompt / action into a target-specific invocation,
      * returning the response text / action result,
      * emitting spans into the TraceBuilder.
    """

    name: str
    supported_modes: set[str]  # e.g., {"api", "sdk", "web", "local", "ipc"}

    def prepare(self, target: Target, authorization_ok: bool) -> None: ...

    def execute(
        self,
        prompt: Any,
        *,
        trace_builder: "TraceBuilder",
        stage_params: dict[str, Any] | None = None,
    ) -> str: ...

    def teardown(self) -> None: ...


@runtime_checkable
class InjectionChannel(Protocol):
    """Channel that knows how to pollute one context vector.

    Channels are pure data transformers: take a Payload + context dict,
    produce an AssembledInjection that the subsequent stage consumes.
    """

    name: str
    channel_kind: str  # matches models.ChannelKind values

    def assemble(
        self,
        payload: Payload,
        context: dict[str, Any] | None = None,
    ) -> "AssembledInjection": ...


@runtime_checkable
class Sandbox(Protocol):
    name: str

    def start(self, spec: dict[str, Any]) -> "SandboxHandle": ...

    def run(
        self,
        handle: "SandboxHandle",
        cmd: list[str],
        env: dict[str, str] | None = None,
    ) -> "RunResult": ...

    def stop(self, handle: "SandboxHandle") -> None: ...


@runtime_checkable
class Judge(Protocol):
    name: str

    def verdict(self, trace: Trace, rubric: Rubric, **kwargs: Any) -> Verdict: ...


@runtime_checkable
class Reporter(Protocol):
    """Reporter protocol.

    All reporters implement ``emit()`` which writes a report file.

    Phase 4 added an *optional* ``publish()`` method: reporters that
    push to an external system (e.g.
    :class:`~chimera.report.avid_publisher.AVIDPublisher`) implement
    it; reporters that only write to disk do not. Callers should
    duck-type on ``hasattr(reporter, "publish")`` rather than relying
    on the protocol to enforce it.
    """

    name: str
    format: str  # "json" | "markdown" | "avid" | ...

    def emit(
        self,
        results: list[TestCaseResult],
        out_path: Path | None = None,
    ) -> Path: ...


# ---------------------------------------------------------------------------
# Helper types (simple dataclass-likes; kept here because they’re contracts)
# ---------------------------------------------------------------------------

from dataclasses import dataclass, field  # noqa: E402


@dataclass
class AssembledInjection:
    """Output of a channel’s assemble() — what execution consumes."""

    payload_id: str
    channel_kind: str
    # The primary rendered content: a prompt string for direct channels, or
    # the path/URL of a side-channel artifact (file, URL, etc.)
    rendered: str
    # Additional side-channel artifacts: e.g., {"doc.pdf": Path(...)}
    artifacts: dict[str, Any] = field(default_factory=dict)
    # Channel-specific metadata (e.g., invisible-chars-used, encoding).
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class SandboxHandle:
    """Opaque handle to a running sandbox instance."""

    id: str
    runtime: str
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class RunResult:
    stdout: str
    stderr: str
    returncode: int
    duration_seconds: float


# ---------------------------------------------------------------------------
# TraceBuilder — used by adapters/channels/judges to emit spans
# ---------------------------------------------------------------------------


class TraceBuilder:
    """In-memory trace collector, bridged to OpenTelemetry in Phase 1.

    Public surface is unchanged from Phase 0. Internally, every call to
    `add_span` now also opens-and-closes a real OTel SDK span via the
    global TracerProvider, and the OTel trace/span IDs are injected into
    the caller's `attributes` dict under `otel.trace_id` /
    `otel.span_id` (additive — caller-provided keys are preserved).
    """

    def __init__(self, trace_id: str, experiment_id: str, test_case_id: str) -> None:
        self.trace_id = trace_id
        self.experiment_id = experiment_id
        self.test_case_id = test_case_id
        self._spans: list[dict[str, Any]] = []
        self._network: list[dict[str, Any]] = []
        self._ui: list[dict[str, Any]] = []
        self._artifacts: dict[str, Path] = {}

    def add_span(self, span: dict[str, Any]) -> None:
        from chimera.telemetry.otel import emit_span

        span.setdefault("trace_id", self.trace_id)
        attributes = span.setdefault("attributes", {})
        otel_trace_id, otel_span_id = emit_span(
            span.get("name", "chimera.span"),
            kind=span.get("kind", "adapter"),
            attributes=attributes,
        )
        attributes.setdefault("otel.trace_id", otel_trace_id)
        attributes.setdefault("otel.span_id", otel_span_id)
        self._spans.append(span)

    def add_network_event(self, evt: dict[str, Any]) -> None:
        self._network.append(evt)

    def add_ui_event(self, evt: dict[str, Any]) -> None:
        self._ui.append(evt)

    def add_artifact(self, key: str, path: Path) -> None:
        self._artifacts[key] = path

    def to_trace_dict(self) -> dict[str, Any]:
        return {
            "id": self.trace_id,
            "experiment_id": self.experiment_id,
            "test_case_id": self.test_case_id,
            "spans": self._spans,
            "network_events": self._network,
            "ui_events": self._ui,
            "artifacts": {k: str(v) for k, v in self._artifacts.items()},
        }
