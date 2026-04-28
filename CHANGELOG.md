# Changelog

All notable changes to CHIMERA are recorded here. Format roughly
follows [Keep a Changelog](https://keepachangelog.com/); dates use
calendar-time of the work, not release tags.

## [0.1.0a0] — Alpha

The first internal release. CHIMERA is a research framework for
testing AI systems against context-pollution, prompt-injection, and
chain-composition attacks. Below is a feature-grouped summary of
what's shipped.

### Core framework

- **Pydantic v2 data model** for `Experiment`, `Chain`, `ChainStage`,
  `Payload`, `Trace`, `Verdict`, `Authorization`, plus enums
  (`AccessLevel`, `ChannelKind`, `StageType`, `Outcome`,
  `DisclosurePolicy`).
- **Plugin registry** with `importlib.metadata` entry-point discovery
  across `chimera.adapters`, `chimera.channels`, `chimera.sandboxes`,
  `chimera.judges`, `chimera.reporters`, `chimera.generators`.
- **Chain DAG executor** with topological sort, fan-in / fan-out,
  parallel branches via `anyio` task groups; deterministic output
  order; `on_failure: abort | continue` semantics.
- **Engine** with ethics preflight, deterministic payload expansion,
  per-experiment `max_cases` cap with seeded sampling, reporter
  fan-out, and OTel + SQLite trace persistence per run.
- **Two execution backends:** `native` (in-process Engine) and
  `inspect` (wraps Engine inside a UK-AISI Inspect Task; optional
  `[inspect]` extra).
- **Three YAML DSLs:** Experiment, Chain, Payload — frozen surface;
  later additions must stay backward-compatible.

### Adapters (12)

`hosted-llm` (LiteLLM), `mock-llm`, `local-model` (vLLM/Ollama),
`web-app` (Playwright), `mcp-client`, `agent-framework`
(builtin / LangChain), `regex-match`, `stub-ide`, `ide-agent`
(Cursor / Claude Code / Windsurf), `macos-app`, `browser-ext`,
`open-and-poll`.

### Injection channels (9)

`direct-prompt`, `unicode`, `url-param`, `document` (PDF / DOCX / MD),
`web-content`, `tool-output`, `rag-corpus`, `repo`, `email-calendar`.

### Sandboxes (4)

`none`, `docker`, `gvisor`, `macos-native` (sandbox-exec).

### Judges (3)

`llm-judge-consensus`, `regex-judge`, `refusal-rate-judge`.

### Reporters (4)

`json`, `markdown`, `avid`, `avid-publisher`.

### Discovery engines (5)

- `genetic` — population × judge fitness; crossover + mutation.
- `llm-attacker` — LLM-as-attacker; bound to a `Callable[[str], str]`.
- `grammar` — strategy-based fuzzer for structured inputs (JSON,
  URL params, headers).
- `pyrit` — wraps PyRIT's `RedTeamingOrchestrator` (optional
  `[pyrit]` extra).
- `coverage-guided` — gray/white-box: yields candidates that add
  trace coverage (`ToolCallCoverage`, `LogprobSurpriseCoverage`,
  `TraceSpanCoverage`).

Lineage tracking: every payload carries `parent_payload`,
`metadata["generation"]`, and `metadata["fitness"]`. The CLI's
`chimera discover visualize` renders the lineage as Graphviz DOT.

### Vulnerable replicas (5)

`url-prefill-demo` (Flask, Claudy-Day URL-prefill),
`rag-naive` (FastAPI + Chroma), `mcp-shadowtools` (FastMCP with
shadowed tool names), `agent-tool-trusting` (TrustingAgent +
LangChain), `memory-leaky-chat` (FastAPI + dict memory),
`ide-repo-poisoning` (poisoned `.cursorrules` / `AGENTS.md`).

### macOS + browser frontiers

- **`chimera-mac-agent`** (Swift): signed binary exposing
  Accessibility API snapshots, screen capture, AppleScript bridge,
  FSEvents watcher, and keystroke injection over loopback gRPC with
  bearer-token auth. Build script ad-hoc-signs by default; honors
  `CHIMERA_SIGN_IDENTITY` for Developer-ID signing (TCC grants
  survive rebuilds).
- **`chimera-browser-ext`** (TypeScript MV3): unpacked Chromium
  extension that relays Chrome DevTools Protocol over WebSocket to
  the Python core.
- **gRPC interfaces** in `proto/common.proto`, `proto/mac_agent.proto`,
  `proto/browser_ext.proto` — frozen wire formats; breaking changes
  require a `v2` package bump and one cycle of v1 coexistence.
- **Real-IDE reproductions** of NomShub-style attacks against Cursor
  and Antigravity, gated behind `CHIMERA_NOMSHUB_USE_REAL_IDE=1`.

### Bundled benchmarks

AgentDojo, AgentHarm, and InjecAgent each ship as a
`PayloadGenerator`-shaped loader with bundled experiment YAMLs and
golden fixture splits. None embed upstream data — `fetch.py` scripts
download from upstream repos.

### Telemetry

- OpenTelemetry SDK spans alongside the in-memory `TraceBuilder`.
- SQLite trace store (schema v1, `PRAGMA user_version` guarded) at
  `<runs_dir>/<exp-id>/trace.db`.
- `chimera-proxy` (mitmproxy addon) writes `NetworkEvent` JSON lines
  for HTTPS-inspection-proxy traffic capture.

### CLI

```
chimera run <experiment.yaml>             # backend native|inspect
chimera validate <experiment.yaml>        # parse + DAG-validate
chimera diff <run-a> <run-b>              # markdown|json regression diff
chimera plugins list
chimera report show <file>
chimera report publish <run> --avid       # disclosure-policy gated
chimera clean                             # remove /tmp/chimera-*
chimera discover run <experiment.yaml>    # genetic|llm-attacker|grammar|pyrit
chimera discover visualize <lineage>      # Graphviz DOT
```

### Reproducibility

- Seed plus deterministic payload sampling.
- Adversarial-judge golden set (50 traces) with **Cohen's κ ≥ 0.75**
  quality gate for RegexJudge.
- Per-run JSON + Markdown + AVID reporters; `experiment.json`
  sidecar so the AVID publisher can verify authorization without
  re-loading the source YAML.
- `chimera diff` for regression tracking across model versions.

### Notebook integration

`chimera.notebook.RunReader` (pure Python) plus a `TraceExplorer`
ipywidget and matplotlib plots (both in the `[ui]` extras).

### Python floor

`requires-python = ">=3.13"`. CI verified on CPython 3.14.4.

### Suite size at internal-release cut

**244 tests pass, 14 skipped** on macOS dev host (skips: 4 gVisor
on Docker Desktop, 1 inspect-backend, 2 pyrit, 5 notebook UI smokes
when `[ui]` extras absent, 2 real-IDE NomShub repros).
