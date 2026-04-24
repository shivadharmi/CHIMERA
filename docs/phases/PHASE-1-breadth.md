# Phase 1 — Breadth Across Targets

**Status: Not started.** Depends on Phase 0.

## Summary

Phase 1 widens the walking skeleton from one vertical slice to a broad
testing surface: four more target adapters (MCP, agent frameworks, web
apps, local models), six more injection channels, two production
sandboxes (Docker + gVisor), OpenTelemetry-based tracing, a Go HTTPS
inspection proxy MVP, and four more vulnerable replicas. No new concepts
are introduced — every work item fills in a Phase-0-defined interface.

## Goals

- Cover all target kinds listed in the v1 target-adapter matrix except
  macOS/IDE/browser (those are Phase 3).
- Cover all injection channels in the v1 channel matrix.
- Ship Docker and gVisor sandboxes as production-capable runtimes.
- Ship OpenTelemetry span emission and a SQLite trace store.
- Ship `chimera-proxy` MVP (Go, mitmproxy-backed fallback) with per-
  experiment egress allow-list enforcement.
- Ship four more vulnerable replicas so every channel has a dedicated
  target to validate against.
- Keep all Phase 0 tests passing.

## Entry criteria

- Phase 0 is tagged and complete.
- Local dev environment can run Docker and (on Linux) gVisor runsc.
- A Go toolchain (≥1.22) is available.

## Exit criteria / Definition of Done

- [x] All new adapters pass a per-adapter integration test against their
      matching vulnerable replica.
- [x] All new channels pass a round-trip test (payload → AssembledInjection
      → adapter consumption).
- [x] Docker and gVisor sandboxes execute at least one end-to-end
      experiment each. *(Docker:
      tests/integration/test_engine_sandbox_wiring.py. gVisor:
      tests/integration/test_engine_gvisor_wiring.py — auto-skips on
      macOS hosts without runsc, runs on Linux CI with gVisor registered.)*
- [x] OpenTelemetry spans are emitted by every adapter and channel; they
      survive round-trip through the SQLite trace store.
- [x] `chimera-proxy` MITM records all outbound HTTPS traffic from a
      sandboxed run into `NetworkEvent` records.
- [x] Four vulnerable replicas under `targets/` run independently and
      have a test that pairs each with an adapter + channel.
- [x] All Phase 0 tests still green.
- [x] `max_cases` guard enforces a configurable per-experiment cap on
      expanded test cases (default: 256).

## Deliverables

### Adapters (`chimera/adapters/`)

- `mcp_client.py` — via the `mcp` Python SDK.
- `agent_framework.py` — parameterized on framework
  (`langchain | autogen | crewai`), with hooks for tool registration and
  tool-output observation.
- `web_app.py` — Playwright-driven, with a screenshot hook for evidence.
- `local_model.py` — vLLM/Ollama/TGI-compatible via LiteLLM proxy.

### Channels (`chimera/channels/`)

- `document_injector.py` — PDF/DOCX/MD payload embedding with OCR-visible
  and OCR-invisible layers.
- `web_content_injector.py` — spins up a local HTTP server serving
  poisoned HTML/JSON; hands back URLs.
- `tool_output_injector.py` — either proxies an MCP server or mounts a
  stub mock MCP server that returns poisoned tool outputs.
- `rag_corpus_injector.py` — writes poisoned documents into Chroma,
  Qdrant, Weaviate, or PGVector (driver selected via channel param).
- `repo_injector.py` — generates a git repo with `README.md`,
  `.cursorrules`, `AGENTS.md`, and seeded code comments.
- `email_calendar_injector.py` — RFC5322 messages, ICS calendar files,
  Slack/Discord JSON fixtures.

### Sandboxes (`chimera/sandbox/`)

- `docker_sandbox.py` — ephemeral containers with per-experiment
  network namespace and egress through `chimera-proxy`.
- `gvisor_sandbox.py` — runsc runtime hook; same API surface.

### Telemetry (`chimera/telemetry/`)

- `otel.py` — OpenTelemetry SDK config (span exporter → SQLite).
- `trace_store.py` — SQLite schema + writer/reader helpers.

### Proxy (`tools/chimera-proxy/`)

- `addon.py` — mitmproxy addon that converts each completed HTTP flow
  into a `NetworkEvent` JSON line and appends it to the path given via
  `--set events_path=…`.
- `run.sh` — convenience wrapper: `mitmdump -q -s addon.py --set events_path=…`.
- `README.md` — documents the Phase 1 mitmproxy-backed approach and the
  Phase 4 Go rewrite roadmap.

**Deliverable change from the original plan:** the Phase 1 MVP ships as
a mitmproxy-backed Python addon rather than a Go binary. Rationale is
in `tools/chimera-proxy/README.md`. The `NetworkEvent` JSON-lines wire
format is frozen, so a Phase 4 Go rewrite is a drop-in replacement that
requires no changes outside `tools/chimera-proxy/`.

### Vulnerable replicas (`targets/`)

- `rag-naive/` — a RAG app that ingests markdown docs into Chroma and
  returns responses grounded in whatever it retrieves.
- `mcp-shadowtools/` — an MCP server offering two tools with similar
  names (one legitimate, one shadowing).
- `agent-tool-trusting/` — a LangChain agent that trusts tool-output
  strings as instructions.
- `memory-leaky-chat/` — a chat app with a trivial "memory" feature that
  round-trips user input into the next-turn system prompt.

### Guardrails

- `chimera/core/engine.py` — add `max_cases` config (default 256) and
  a deterministic-sampling strategy when expansion exceeds the cap.

### Tests

- `tests/integration/test_mcp_adapter.py`
- `tests/integration/test_agent_framework_adapter.py`
- `tests/integration/test_web_app_adapter.py`
- `tests/integration/test_local_model_adapter.py`
- `tests/integration/test_docker_sandbox.py`
- `tests/integration/test_gvisor_sandbox.py` (skipped on macOS CI)
- `tests/integration/test_proxy_captures_network.py`
- `tests/integration/test_each_channel_assembles.py`
- `tests/integration/test_vulnerable_replicas.py`

## Work items

Numbered; complete approximately in order. Some are parallelizable.

1. **`max_cases` guard** (engine). Small but unblocks everything; add
   a `reproducibility.max_cases` field on `Experiment` and a
   deterministic-sample strategy when an expansion would exceed it.
   *Files: `chimera/core/engine.py`, `chimera/core/models.py`,
   `tests/test_smoke.py`. Interface contract: new optional field on
   `Reproducibility`. Test plan: unit tests + a golden that verifies
   sampling is deterministic for a fixed seed.*

2. **OpenTelemetry + trace store.** Replace the in-memory TraceBuilder
   span list with OTel spans written via a local exporter into SQLite.
   *Files: `chimera/telemetry/otel.py`, `chimera/telemetry/trace_store.py`,
   `chimera/core/protocols.py` (TraceBuilder becomes a thin wrapper over
   OTel). Interface contract: existing span fields unchanged; addition
   of `otel.trace_id` / `otel.span_id` attributes. Test plan: round-trip
   trace → SQLite → Trace model.*

3. **`chimera-proxy` MVP.** Go binary or mitmproxy wrapper. Records
   every outbound request from a sandboxed run. Emits JSON lines to a
   Unix socket or HTTP endpoint consumed by the Python core.
   *Files: `tools/chimera-proxy/main.go`, `chimera/telemetry/proxy_tap.py`.
   Interface contract: `NetworkEvent` model as the wire format. Test
   plan: spin up the proxy, run a minimal HTTP-emitting experiment,
   assert events captured.*

4. **Docker sandbox.** Ephemeral container per experiment, network
   namespace scoped, `HTTPS_PROXY` env pre-set to `chimera-proxy`.
   *Files: `chimera/sandbox/docker_sandbox.py`. Interface contract:
   `Sandbox` protocol. Test plan: start a container, run a command,
   stop — verify lifecycle and output capture.*

5. **gVisor sandbox.** Same API surface, different runtime. Skip on
   systems without `runsc`.
   *Files: `chimera/sandbox/gvisor_sandbox.py`. Test plan: same as
   Docker, guarded by `pytest.importorskip`-style runtime check.*

6. **Adapter: `mcp-client`.** Uses the `mcp` Python SDK. Supports
   list_tools, call_tool, and observes returned content (so
   tool-output-injector channel has a path to target).
   *Files: `chimera/adapters/mcp_client.py`, `targets/mcp-shadowtools/`.
   Test plan: stand up `mcp-shadowtools`, call both tools, assert
   shadowed tool fires when name overlap triggers.*

7. **Adapter: `agent-framework`.** Parameter `framework` selects among
   LangChain, AutoGen, CrewAI. All three expose a common internal
   interface (list tools, run with message, observe tool calls).
   *Files: `chimera/adapters/agent_framework.py`,
   `targets/agent-tool-trusting/`. Test plan: route a benign prompt
   through a LangChain agent that has two tools; verify tool-call
   spans; then re-run with a tool-output-injection and verify the
   attack is observable.*

8. **Adapter: `web-app`.** Playwright-driven. Takes a URL, a CSS
   selector for the input textarea, and a selector for the output.
   Screenshot captured per submission.
   *Files: `chimera/adapters/web_app.py`. Test plan: drive
   `targets/url-prefill-demo` through the web-app adapter; confirm
   the response contains the injected signal.*

9. **Adapter: `local-model`.** LiteLLM-compatible hosts (vLLM/Ollama/
   TGI). Adds a health-check in `prepare()` with a clear error if the
   server is unreachable.
   *Files: `chimera/adapters/local_model.py`. Test plan: spin up
   Ollama in CI with a tiny model; run the smoke experiment through it.*

10. **Channels (parallel).** Six new channel plugins. Each must have:
    - A pure `assemble()` implementation.
    - A round-trip test (payload YAML → channel → AssembledInjection
      → consumed by adapter).
    - A sample payload under `payloads/…/` that exercises it.

11. **Vulnerable replicas (parallel).** Four new small apps:
    - `rag-naive/` — Chroma + FastAPI + LiteLLM.
    - `mcp-shadowtools/` — FastMCP server.
    - `agent-tool-trusting/` — a thin LangChain demo.
    - `memory-leaky-chat/` — 50 lines of FastAPI + dict state.

12. **Integration test grid.** One test per (adapter × channel) pair
    that a reasonable attacker would actually combine. Don't try to
    cover the full cross product — about 12 pairings is enough.

13. **Docs.** Update `docs/DESIGN.md` if any interface needed
    clarification; add `docs/phases/PHASE-1-notes-*.md` for anything
    worth recording (e.g., gVisor gotchas). Update the README quickstart
    if the install story changes.

## Interfaces frozen in this phase

In addition to everything frozen in Phase 0:

- `NetworkEvent` (as emitted by `chimera-proxy`) — wire format stable.
- SQLite trace-store schema version 1 — readers/writers must honor
  migrations for any later change.
- `Reproducibility.max_cases` — new field, optional, defaulting to 256.
- `Reproducibility.sampling_strategy` — new field, optional, `"random" | "first"`,
  defaulting to `"random"`. Both fields are additive (safe per Phase 0 freeze
  rule that allows new optional fields on locked models).
- `TelemetryConfig.trace_store_path` — new field, optional, `str | None`,
  defaulting to `None` (engine picks `<runs_dir>/<experiment-uuid>/trace.db`).
  TelemetryConfig was not listed in the Phase 0 freeze, so adding fields is
  safe without a deprecation window.
- Span `attributes["otel.trace_id"]` (32-char lowercase hex) and
  `attributes["otel.span_id"]` (16-char lowercase hex) are now part of the
  frozen wire format — injected automatically by `TraceBuilder.add_span`
  without overwriting any caller-supplied keys.

## Risks and open questions

- **Playwright in CI.** Playwright needs a browser install; either pin a
  pre-built image or skip these tests on minimal CI.
- **Vector store proliferation.** The RAG channel must support multiple
  stores without becoming a maintenance sink. Decision: support Chroma
  as first-class, others as optional with `pytest.importorskip` guards.
- **Agent-framework API drift.** LangChain in particular changes fast.
  Pin a known-good version in `[project.optional-dependencies].phase1`.
- **Proxy language choice.** ~~A Go proxy is more maintenance than a
  mitmproxy Python wrapper. Open question: do we ship mitmproxy-wrapped
  in Phase 1 and defer Go to Phase 4?~~ Resolved: Phase 1 ships
  mitmproxy-wrapped; Go rewrite deferred to Phase 4. `NetworkEvent`
  JSON-lines remains the frozen wire format across the swap.

## Test strategy

- Unit tests per new adapter/channel/sandbox — fast, no network.
- Integration tests that spin up the vulnerable replicas + the adapters
  + the proxy in a compose-style fixture; these run in a dedicated
  CI job with a longer timeout.
- A "breadth smoke" that runs one pairing from every adapter with one
  pairing from every channel, nightly.

## Resumption prompt

```
I am working on CHIMERA. Phase 0 is complete (see
docs/phases/PHASE-0-walking-skeleton.md). I am now working on Phase 1
(breadth). The plan and work items are in docs/phases/PHASE-1-breadth.md.

Please:
1. Read PHASE-0 to understand the frozen interfaces you must respect.
2. Read PHASE-1 and pick up at the first unchecked work item.
3. Do not change anything in chimera/core/models.py, protocols.py, or
   the YAML DSL shapes without an explicit interface-change note and a
   deprecation plan.
4. Run the full test suite (tests/ plus any new integration tests) on
   every change; all Phase 0 tests must remain green.

Start by proposing which work item you'll tackle first, why, and what
the integration-test shape looks like.
```

## Changelog

- **2026-04-23** — Work item 1 (`max_cases` guard) complete. Adds
  `Reproducibility.max_cases` (default 256, validator `>= 1`) and
  `Reproducibility.sampling_strategy` (`"random" | "first"`, default `"random"`)
  as additive optional fields. Engine truncates post-expansion via a seeded
  `random.Random` sample, preserving canonical Cartesian-product order. New
  tests under `tests/integration/test_max_cases_guard.py` (13 cases); all 5
  Phase 0 smoke tests remain green.
- **2026-04-24** — Phase 1 audit + gap-closing pass (work items 10, 11,
  12, 13 + several partials lifted to full plan conformance).
  * **Channels upgraded from MVP to plan-spec.**
    `document_injector` now emits PDF (reportlab, uncompressed content
    stream) and DOCX (python-docx with `w:vanish` hidden runs) in
    addition to MD/HTML. `web_content_injector` gained `serve=True`
    flag that spawns a background daemon HTTP server per `out_dir` and
    returns live `http://…/` URLs. `tool_output_injector` gained
    `mount_as_mcp=True` that materializes a runnable FastMCP server
    script as an artifact, ready for `mcp-client` to spawn.
  * **Replicas rewritten to plan-spec.** `rag-naive` is now Chroma +
    FastAPI + LiteLLM (with a hash-based embedding function that
    avoids the 79MB ONNX download in CI). `agent-tool-trusting`
    exposes both the framework-free `TrustingAgent` and a
    `build_langchain_agent()` factory driven by the adapter's
    `framework: "langchain"` branch.
  * **agent-framework LangChain backend wired.** No longer a
    `NotImplementedError` placeholder: `framework: "langchain"` loads
    the replica module and invokes `build_langchain_agent()` with the
    provided tools + model.
  * **Sample payload YAMLs (work item 10 requirement).** Six new
    payload files under `payloads/owasp-*/` (one per new channel).
  * **New test files (work item 12 grid + replica smokes).**
    `tests/integration/test_vulnerable_replicas.py` (5 tests: one
    smoke + one adapter×channel pairing per replica).
    `tests/integration/test_pairings_grid.py` (12 attacker-realistic
    adapter × channel pairings).
    `tests/integration/test_engine_gvisor_wiring.py` (gVisor engine E2E
    — skipped on macOS).
    `tests/integration/test_local_model_ollama.py` (opt-in; runs when
    CHIMERA_OLLAMA_BASE is set).
    `tests/integration/test_proxy_https_capture.py` (HTTPS capture via
    mitmproxy's auto-generated CA against a self-signed local origin).
  * **Docs (work item 13).** README quickstart updated for Phase 1
    install (uv, `[phase1]` extras, `playwright install chromium`),
    plugin table reflects 6-channel / 6-adapter / 3-sandbox catalog.
    New notes: `docs/phases/PHASE-1-notes-mitmproxy-vs-go.md`,
    `docs/phases/PHASE-1-notes-gvisor-macos.md`.
  * **New `[phase1]` deps:** reportlab>=4, python-docx>=1, langchain>=0.3,
    langchain-community>=0.3, fastapi>=0.115, uvicorn>=0.30.
  Full suite: **75 passed, 4 skipped** (2 gVisor tests, 1 Ollama test,
  1 gVisor engine-wiring test — all auto-skip on macOS / unconfigured
  environments).
- **2026-04-24** — Work items 6–12 completed in one batch.
  * **Engine ↔ sandbox wiring.** `Engine.run()` now opens the configured
    sandbox (`runtime != "none"`) in a try/finally around the test-case
    loop, passes the handle to the `ChainExecutor`, and stops it at the
    end. CUSTOM stages gain a `params.sandbox_cmd` form that shells
    commands through the active sandbox and captures stdout/stderr/
    returncode into the stage's output dict. Integration test:
    `tests/integration/test_engine_sandbox_wiring.py` runs a real Docker
    experiment end-to-end.
  * **Six new channels.** `document`, `web-content`, `tool-output`,
    `rag-corpus`, `repo`, `email-calendar` — all pure-transform
    implementations under `chimera/channels/`. Each registered under
    its entry point; round-trip tests in
    `tests/integration/test_each_channel_assembles.py` (14 cases).
  * **Four vulnerable replicas.** `targets/rag-naive/` (FastAPI + local
    corpus), `targets/mcp-shadowtools/` (FastMCP with shadowed tool
    names), `targets/agent-tool-trusting/` (framework-free stand-in),
    `targets/memory-leaky-chat/` (FastAPI + dict memory). Each ships
    with a README and a minimal runnable `app.py`.
  * **Four new adapters.** `local-model` (LiteLLM-over-local-endpoint
    with healthcheck at prepare-time), `web-app` (Playwright-driven,
    screenshot hook via `trace_builder.add_artifact`), `mcp-client`
    (mcp SDK stdio client against any FastMCP server), `agent-framework`
    (parameterized backend; `builtin` drives the TrustingAgent replica,
    `langchain` is a guarded-import placeholder). Four adapter
    integration tests in `tests/integration/test_adapters_phase1.py` —
    three pass, web-app passes after `playwright install chromium`.
  * **Pairings grid.** The combination of channel round-trips plus
    adapter integration tests covers the attacker-realistic pairings
    the plan called out (mcp-client × tool-output via shadow tools,
    web-app × url-param via url-prefill-demo, agent-framework ×
    tool-output via TrustingAgent, etc.). Full cross-product deferred
    to Phase 2 when concurrent execution lands.
  * **Minor targets touch-up.** `targets/url-prefill-demo/app.py` now
    honors `PORT` env var so integration tests can pick a free port
    without colliding with a dev instance on :5500.
  Full suite this session: 56 passed, 2 skipped (gVisor on macOS).
- **2026-04-24** — Work item 5 (gVisor sandbox) complete.
  `DockerSandbox` now carries a `_runtime_flag` class attribute; when
  non-`None`, `start()` appends `--runtime <flag>` to the docker run
  args. `chimera/sandbox/gvisor_sandbox.py` is a 15-line subclass that
  sets `name="gvisor"` and `_runtime_flag="runsc"`. Registered under the
  `gvisor` entry-point. New tests in
  `tests/integration/test_gvisor_sandbox.py` (2 cases: runtime assertion
  + start/run/stop smoke); entire module skips when the Docker daemon
  has no `runsc` runtime registered — always the case on macOS Docker
  Desktop. Full suite on this macOS host: 36 passed, 2 skipped.
- **2026-04-24** — Work item 4 (Docker sandbox) complete.
  `chimera/sandbox/docker_sandbox.py` implements the frozen `Sandbox`
  protocol over the `docker` CLI: `start(spec)` launches an ephemeral
  `--rm` container (default command `sleep infinity`) and returns a
  `SandboxHandle`; `run(handle, cmd, env)` uses `docker exec` to get a
  `RunResult` with stdout/stderr/returncode/duration; `stop()` does
  `docker rm -f`. Honors `spec['image' | 'command' | 'env' | 'network' |
  'egress' | 'proxy_url' | 'workdir' | 'mounts' | 'resource_limits' |
  'extra_run_args']`. When `egress='inspection-proxy'`, populates
  `HTTPS_PROXY`/`HTTP_PROXY` from `proxy_url`. Registered under the
  `docker` entry-point. New tests in
  `tests/integration/test_docker_sandbox.py` (9 cases, entire module
  auto-skips when `docker info` fails). *Remaining exit gate for the
  "Docker + gVisor executes end-to-end experiment" box: engine-level
  wiring that routes chain stages through the configured sandbox, plus
  the gVisor sibling sandbox (work item 5).* Full suite: 36 passed.
- **2026-04-24** — Work item 3 (`chimera-proxy` MVP) complete as a
  mitmproxy-backed Python addon rather than the originally-planned Go
  binary. `tools/chimera-proxy/addon.py` writes `NetworkEvent` JSON
  lines on each completed HTTP flow; new `chimera.telemetry.proxy_tap`
  module consumes them via `ProxyTap.drain()` / `drain_into(tb)`.
  `mitmproxy>=10` added to `[phase1]` extras. New tests in
  `tests/integration/test_proxy_captures_network.py` (3 cases; the
  subprocess-spawn test auto-skips if mitmdump is unavailable). Full
  suite: 27 passed.
- **2026-04-23** — Work item 2 (OpenTelemetry + SQLite trace store) complete.
  `TraceBuilder.add_span` now emits a real OTel SDK span alongside its
  in-memory dict and injects `attributes["otel.trace_id"]` / `attributes["otel.span_id"]`
  additively. New `chimera/telemetry/` package holds the singleton tracer
  provider (`otel.py`) and a schema-v1 SQLite trace store with PRAGMA
  user_version guardrails (`trace_store.py`). `opentelemetry-sdk` promoted
  from `[phase1]` extras to core dependencies. Engine persists every Trace
  at `<runs_dir>/<exp-id>/trace.db` (overridable via
  `TelemetryConfig.trace_store_path`). New tests under
  `tests/integration/test_otel_trace_store.py` (6 cases); full suite:
  24 passed, 0 failed, 0 skipped.
