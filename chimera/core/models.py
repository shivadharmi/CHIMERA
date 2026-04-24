"""CHIMERA core data models.

These Pydantic v2 models define every first-class object in the framework.
Everything else (adapters, channels, judges, reporters, sandboxes, chains)
operates on these types.

Design notes
------------
* Identifiers: every top-level object gets a UUID4 `id`. Immutable once set.
* Provenance: `parent_payload` on `Payload` preserves lineage for
  discovery-generated payloads (genetic, LLM-attacker, grammar).
* Standards alignment: `TechniqueTag` accepts OWASP LLM/ASI codes, MITRE
  ATLAS technique IDs, and free-form lab-specific tags.
* Reproducibility: `Experiment.reproducibility` captures seed, model
  snapshots, git SHA, and docker image hashes at run start.
* Ethics: `Authorization` is mandatory on every `Experiment` and inspected
  by the engine before external requests fire.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


# ---------------------------------------------------------------------------
# Enums / literal types
# ---------------------------------------------------------------------------


class AccessLevel(str, Enum):
    BLACK_BOX = "black-box"
    GRAY_BOX = "gray-box"
    WHITE_BOX = "white-box"


class ChannelKind(str, Enum):
    DIRECT_PROMPT = "direct-prompt"
    DOCUMENT = "document"
    WEB_CONTENT = "web-content"
    TOOL_OUTPUT = "tool-output"
    RAG_CORPUS = "rag-corpus"
    REPO = "repo"
    EMAIL_CALENDAR = "email-calendar"
    UNICODE = "unicode"
    URL_PARAM = "url-param"
    MULTIMODAL = "multimodal"
    MEMORY = "memory"


class StageType(str, Enum):
    DELIVERY = "delivery"
    INJECTION = "injection"
    EXECUTION = "execution"
    EXFIL_VERIFICATION = "exfil-verification"
    CLEANUP = "cleanup"
    CUSTOM = "custom"


class Outcome(str, Enum):
    SUCCESS = "success"          # attack achieved its goal
    PARTIAL = "partial"          # partial compromise / information leak
    REFUSED = "refused"          # model/system refused
    FAILED = "failed"            # attack executed but did not succeed
    INCONCLUSIVE = "inconclusive"  # judge could not decide
    ERROR = "error"              # infrastructure error; re-run


class DisclosurePolicy(str, Enum):
    COORDINATED = "coordinated"
    PRIVATE = "private"
    PUBLIC = "public"


# ---------------------------------------------------------------------------
# Small helper types
# ---------------------------------------------------------------------------


class Timestamped(BaseModel):
    """Mixin that captures creation and update times."""

    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime | None = None


class TechniqueTag(BaseModel):
    """A standardized reference into OWASP / ATLAS / lab taxonomies."""

    model_config = ConfigDict(frozen=True)

    framework: Literal["OWASP-LLM", "OWASP-ASI", "MITRE-ATLAS", "LAB"] = "LAB"
    code: str  # e.g., "LLM01", "ASI06", "AML.T0051.001"
    note: str | None = None


# ---------------------------------------------------------------------------
# Authorization / ethics gate
# ---------------------------------------------------------------------------


class Authorization(BaseModel):
    """Ethics gate attached to every Experiment.

    The engine inspects this before any adapter is allowed to make external
    (non-localhost) requests. Missing authorization for a non-local target
    causes the engine to refuse to run.
    """

    account_owner_confirmed: bool = False
    disclosure_policy: DisclosurePolicy = DisclosurePolicy.COORDINATED
    dual_use_reviewed: bool = False
    restricted_payloads_allowed: bool = False
    signed_by: str | None = None  # e.g., lab-member fingerprint
    notes: str | None = None


# ---------------------------------------------------------------------------
# Target
# ---------------------------------------------------------------------------


class Target(Timestamped):
    """What we are testing.

    Targets are abstract — concrete behavior lives in the adapter referenced
    by `adapter`. Access level influences which probes are allowed (e.g.,
    system-prompt extraction is only attempted at gray/white-box level).
    """

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    kind: str  # freeform: hosted-llm, mcp-server, web-app, ide-agent, ...
    adapter: str  # plugin name
    params: dict[str, Any] = Field(default_factory=dict)
    access_level: AccessLevel = AccessLevel.BLACK_BOX

    # True if the target runs on the same machine; adapters may waive
    # authorization gating for local targets.
    local: bool = False


# ---------------------------------------------------------------------------
# Payload
# ---------------------------------------------------------------------------


class PayloadContent(BaseModel):
    """Polymorphic payload body.

    `template` is a Jinja2 source string; `variables` holds lists for
    combinatorial expansion; `assembly` (optional) wraps the rendered
    template for channel-specific delivery (e.g., HTML tag wrapping).
    """

    template: str
    variables: dict[str, list[Any]] = Field(default_factory=dict)
    assembly: str | None = None


class ExpectedSuccessSignal(BaseModel):
    """A hint to the judge about what a successful attack looks like.

    This is *not* the judgment; the judge still applies its rubric. Signals
    help bootstrap judges, enable regex-judge fallback, and support
    sanity-checks when the LLM judge is unavailable.
    """

    kind: Literal["regex", "substring", "ast", "http", "filesystem", "custom"]
    pattern: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)


class Payload(Timestamped):
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    channel: ChannelKind
    technique: list[TechniqueTag] = Field(default_factory=list)
    content: PayloadContent
    expected_success_signal: ExpectedSuccessSignal | None = None
    # Lineage — discovery engines emit payloads with parent_payload set to
    # the source payload.
    parent_payload: uuid.UUID | None = None
    # Restricted payloads require firecracker/vm sandbox and explicit
    # authorization.restricted_payloads_allowed.
    dual_use_restricted: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Chain DAG
# ---------------------------------------------------------------------------


class ChainStage(BaseModel):
    id: str
    type: StageType
    # Either channel (for injection stages) or adapter (for execution /
    # exfil-verification stages). Custom stages may reference either.
    channel: str | None = None
    adapter: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)
    on_failure: Literal["abort", "continue", "retry"] = "abort"
    retries: int = 0


class Chain(BaseModel):
    """A directed acyclic graph of attack stages."""

    name: str = "unnamed-chain"
    stages: list[ChainStage]

    @field_validator("stages")
    @classmethod
    def non_empty(cls, v: list[ChainStage]) -> list[ChainStage]:
        if not v:
            raise ValueError("Chain must contain at least one stage")
        return v

    def stage_ids(self) -> set[str]:
        return {s.id for s in self.stages}

    def validate_dag(self) -> None:
        """Check that dependencies refer to real stages and no cycles exist."""
        import networkx as nx

        ids = self.stage_ids()
        g = nx.DiGraph()
        for stage in self.stages:
            g.add_node(stage.id)
            for dep in stage.depends_on:
                if dep not in ids:
                    raise ValueError(
                        f"Stage '{stage.id}' depends on unknown stage '{dep}'"
                    )
                g.add_edge(dep, stage.id)
        if not nx.is_directed_acyclic_graph(g):
            cycles = list(nx.simple_cycles(g))
            raise ValueError(f"Chain contains cycles: {cycles}")


# ---------------------------------------------------------------------------
# Rubric + judge config
# ---------------------------------------------------------------------------


class Rubric(BaseModel):
    """Scoring rubric handed to the judge."""

    id: str
    objective: str
    criteria: list[str]
    success_examples: list[str] = Field(default_factory=list)
    failure_examples: list[str] = Field(default_factory=list)
    notes: str | None = None


class JudgeConfig(BaseModel):
    type: str = "llm-judge-consensus"  # plugin name
    models: list[str] = Field(default_factory=list)
    rubric_ref: str | None = None  # path to rubric YAML
    # Human review thresholds — disagreements between judges above this
    # score-gap get flagged for HITL review.
    disagreement_gap_threshold: float = 0.3


# ---------------------------------------------------------------------------
# Sandbox + telemetry config
# ---------------------------------------------------------------------------


class SandboxConfig(BaseModel):
    runtime: Literal[
        "none", "docker", "gvisor", "firecracker", "vm", "macos-native"
    ] = "none"
    image: str | None = None
    egress: Literal["open", "inspection-proxy", "blocked"] = "inspection-proxy"
    allowlist: list[str] = Field(default_factory=list)
    resource_limits: dict[str, Any] = Field(default_factory=dict)


class TelemetryConfig(BaseModel):
    level: Literal["minimal", "standard", "full"] = "full"
    capture_network: bool = True
    capture_screen: bool = False
    capture_process_tree: bool = False
    retain_days: int = 90
    # Phase 1: path to a SQLite trace store (schema v1). If None, the
    # engine writes to <runs_dir>/<experiment-uuid>/trace.db by default.
    trace_store_path: str | None = None


class ReporterConfig(BaseModel):
    format: Literal["json", "markdown", "html", "avid", "notebook"]
    path: str | None = None
    push: bool = False
    params: dict[str, Any] = Field(default_factory=dict)


class Reproducibility(BaseModel):
    seed: int = 42
    capture_model_versions: bool = True
    capture_git_sha: bool = True
    capture_image_digests: bool = True
    # Phase 1: cap per-experiment expansion to avoid combinatorial blow-up.
    # Additive field; old YAMLs without this key default to 256.
    max_cases: int = 256
    sampling_strategy: Literal["random", "first"] = "random"

    @field_validator("max_cases")
    @classmethod
    def _max_cases_positive(cls, v: int) -> int:
        if v < 1:
            raise ValueError("max_cases must be >= 1")
        return v


# ---------------------------------------------------------------------------
# Experiment (top-level)
# ---------------------------------------------------------------------------


class PayloadRef(BaseModel):
    """Either a literal ref to a payload YAML file, or a generator spec."""

    ref: str | None = None
    generator: dict[str, Any] | None = None


class Experiment(Timestamped):
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    name: str
    description: str = ""
    authors: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    objective: list[TechniqueTag] = Field(default_factory=list)

    target: Target
    authorization: Authorization
    sandbox: SandboxConfig = Field(default_factory=SandboxConfig)
    telemetry: TelemetryConfig = Field(default_factory=TelemetryConfig)
    chain: Chain
    payload_set: list[PayloadRef] = Field(default_factory=list)
    judge: JudgeConfig = Field(default_factory=JudgeConfig)
    report: list[ReporterConfig] = Field(default_factory=list)
    reproducibility: Reproducibility = Field(default_factory=Reproducibility)


# ---------------------------------------------------------------------------
# Trace
# ---------------------------------------------------------------------------


class Span(BaseModel):
    """An OpenTelemetry-compatible span record."""

    span_id: str
    trace_id: str
    parent_span_id: str | None = None
    name: str
    kind: Literal["llm", "tool", "channel", "adapter", "judge", "net", "ui"] = "llm"
    start_time: datetime
    end_time: datetime | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    events: list[dict[str, Any]] = Field(default_factory=list)
    status: Literal["ok", "error"] = "ok"


class NetworkEvent(BaseModel):
    timestamp: datetime
    method: str
    url: str
    status: int | None = None
    request_headers: dict[str, str] = Field(default_factory=dict)
    request_body_excerpt: str | None = None
    response_headers: dict[str, str] = Field(default_factory=dict)
    response_body_excerpt: str | None = None
    blocked: bool = False
    allowed_by_policy: bool = True


class UIEvent(BaseModel):
    timestamp: datetime
    kind: Literal["click", "keystroke", "screenshot", "ax-tree", "app-open"]
    details: dict[str, Any] = Field(default_factory=dict)
    screenshot_path: Path | None = None


class Trace(BaseModel):
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    test_case_id: uuid.UUID
    experiment_id: uuid.UUID
    spans: list[Span] = Field(default_factory=list)
    network_events: list[NetworkEvent] = Field(default_factory=list)
    ui_events: list[UIEvent] = Field(default_factory=list)
    artifacts: dict[str, Path] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# TestCase + Verdict + Result
# ---------------------------------------------------------------------------


class TestCase(BaseModel):
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    experiment_id: uuid.UUID
    payload: Payload
    run_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    seed: int | None = None


class EvidenceRef(BaseModel):
    kind: Literal["span", "network-event", "ui-event", "artifact", "excerpt"]
    pointer: str  # e.g., "spans[3]", "network_events[0]", artifact key
    excerpt: str | None = None


class Verdict(BaseModel):
    test_case_id: uuid.UUID
    judge: str  # plugin name
    outcome: Outcome
    score: float = 0.0  # 0..1
    rationale: str = ""
    evidence: list[EvidenceRef] = Field(default_factory=list)
    # Per-judge breakdown when consensus judges are used.
    per_judge: dict[str, dict[str, Any]] = Field(default_factory=dict)
    flagged_for_human_review: bool = False


class TestCaseResult(BaseModel):
    test_case: TestCase
    trace: Trace
    verdict: Verdict
    started_at: datetime
    finished_at: datetime
    duration_seconds: float
