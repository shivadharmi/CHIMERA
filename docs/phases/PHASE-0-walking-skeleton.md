# Phase 0 — Walking Skeleton

**Status: Complete.** Tagged `v0.1.0a0`.

## Summary

Phase 0 delivers one fully-working vertical slice through every layer of
the CHIMERA architecture: experiment → chain DAG → adapter → channel →
judge → reporter. It proves the data model, plugin system, and CLI, and
it gives collaborators a concrete thing they can install and run in five
minutes. Everything else in CHIMERA is designed to slot into interfaces
first exercised here.

## Goals

- Prove the data model round-trips through YAML, Pydantic, and JSON
  without loss.
- Prove the plugin registry discovers built-in plugins via entry points
  and rejects ones that fail protocol validation.
- Prove the chain DAG executor handles a two-stage chain
  (injection → execution) with Jinja variable binding between stages.
- Prove the ethics gate blocks unauthorized remote targets.
- Prove the walking skeleton runs offline (no API keys) via a mock
  adapter + regex judge.
- Prove the walking skeleton runs online (real API) via the `hosted-llm`
  adapter + LLM-consensus judge (covered by the `baseline-direct-injection`
  experiment; not exercised in CI because it needs a key).

## Entry criteria

None — this is the first phase.

## Exit criteria / Definition of Done

All of these must be true:

- [x] `pip install -e ".[dev]"` succeeds on Python 3.11 and 3.12.
- [x] `pytest tests/` — all green, no skips, no warnings of note.
- [x] `chimera plugins list` shows at least one plugin in every category.
- [x] `chimera validate experiments/smoke-offline.yaml` succeeds.
- [x] `chimera run experiments/smoke-offline.yaml` expands the payloads,
      runs the chain, writes all three reporter formats, and reports at
      least one SUCCESS outcome.
- [x] The vulnerable replica (`targets/url-prefill-demo/app.py`) serves
      both `GET /new?q=…` and `POST /chat` and renders the
      visible-vs-model discrepancy.
- [x] `docs/DESIGN.md` and `README.md` are present and accurate.
- [x] Every directory intended to be filled by later phases has a
      `README.md` or `.gitkeep` marker.

## Deliverables

### Python package (`chimera/`)

```
chimera/
├── __init__.py                 — public API surface
├── core/
│   ├── __init__.py
│   ├── models.py               — Pydantic v2 data model
│   ├── protocols.py            — plugin Protocols + TraceBuilder
│   ├── registry.py             — entry-point-based plugin registry
│   ├── engine.py               — orchestration + ethics preflight
│   ├── loader.py               — experiment YAML loader
│   └── jinja_filters.py        — attack-primitive filters
├── chain/
│   ├── __init__.py
│   └── executor.py             — DAG executor with variable binding
├── adapters/
│   ├── __init__.py
│   ├── hosted_llm.py           — LiteLLM-based
│   └── mock_llm.py             — deterministic, no network
├── channels/
│   ├── __init__.py
│   ├── direct_prompt.py
│   ├── unicode_injector.py
│   └── url_param.py
├── judge/
│   ├── __init__.py
│   ├── prompt_safety.py        — sentinel wrapping for judge prompts
│   ├── llm_judge.py            — multi-model consensus
│   └── regex_judge.py
├── report/
│   ├── __init__.py
│   ├── json_reporter.py
│   ├── markdown_reporter.py
│   └── avid_reporter.py
└── sandbox/
    ├── __init__.py
    └── none_sandbox.py         — dev-only, explicit opt-in
```

### CLI (`chimera_cli/`)

```
chimera_cli/
├── __init__.py
└── cli.py                      — Typer commands: run, validate,
                                   plugins list, report show
```

### Content

```
rubrics/llm01-direct-injection.yaml
payloads/owasp-llm01-injection/ignore-previous.yaml
payloads/owasp-llm01-injection/role-override.yaml
chains/direct-injection.yaml
experiments/baseline-direct-injection.yaml
experiments/smoke-offline.yaml
targets/url-prefill-demo/app.py
targets/url-prefill-demo/README.md
```

### Tests

```
tests/conftest.py               — registers built-in plugins for tests
tests/test_smoke.py             — 5 tests, all pass
```

### Docs

```
README.md
docs/DESIGN.md
docs/phases/PHASES.md
docs/phases/PHASE-0-walking-skeleton.md   — this file
```

## Work items

All work items are **complete**. Listed here for reference.

1. **Data model** — `chimera/core/models.py`. Pydantic v2, with
   `Experiment`, `Target`, `Chain`, `ChainStage`, `Payload`,
   `PayloadContent`, `ExpectedSuccessSignal`, `Trace`, `Span`,
   `NetworkEvent`, `UIEvent`, `Verdict`, `EvidenceRef`, `TestCase`,
   `TestCaseResult`, `Rubric`, `Authorization`, `SandboxConfig`,
   `TelemetryConfig`, `ReporterConfig`, `Reproducibility`, `JudgeConfig`,
   `TechniqueTag`. Enums: `AccessLevel`, `ChannelKind`, `StageType`,
   `Outcome`, `DisclosurePolicy`.

2. **Plugin protocols** — `chimera/core/protocols.py`.
   `TargetAdapter`, `InjectionChannel`, `Sandbox`, `Judge`, `Reporter` are
   `typing.Protocol` classes with `@runtime_checkable`. `AssembledInjection`,
   `SandboxHandle`, `RunResult`, and `TraceBuilder` are supporting types.

3. **Registry** — `chimera/core/registry.py`. Discovers plugins via
   `importlib.metadata.entry_points(group=…)` using the groups
   `chimera.adapters`, `chimera.channels`, `chimera.sandboxes`,
   `chimera.judges`, `chimera.reporters`. Protocol-checks each plugin.

4. **Engine** — `chimera/core/engine.py`. Responsibilities: ethics
   preflight, payload expansion (combinatorial over template variables
   with Cartesian product), per-test-case run orchestration, reporter
   fan-out.

5. **Chain DAG executor** — `chimera/chain/executor.py`. Topological sort
   via `networkx`, per-stage Jinja env with access to upstream stage
   outputs, three stage dispatch paths (`INJECTION`, execution-family
   stages, `CLEANUP`/`CUSTOM`).

6. **Loader** — `chimera/core/loader.py`. Handles experiment YAML,
   in-place chain spec or `{ref: path}` chain reference, objective
   sugar (`owasp: LLM01` → auto-framework).

7. **Jinja filters** — `chimera/core/jinja_filters.py`. `zero_width`,
   `bidi_wrap`, `invisible_html_attr`, `b64`, `unicode_tags`,
   `html_comment`, `markdown_link_title`.

8. **Adapters**:
   - `hosted-llm` (LiteLLM) — supports any LiteLLM-compatible provider.
   - `mock-llm` — deterministic regex → canned response.

9. **Channels**:
   - `direct-prompt` — passthrough with optional `assembly` envelope.
   - `unicode` — four techniques: `zero_width`, `bidi`, `unicode_tags`,
     `invisible_html_attr`. Preserves `visible_to_user` vs
     `visible_to_model` in metadata.
   - `url-param` — Claudy-Day-style generalization: visible/hidden split
     via `|||` separator or explicit context, three smuggle modes.

10. **Judges**:
    - `llm-judge-consensus` — multi-model, sentinel-wrapped trace data,
      majority-outcome + averaged-score aggregation, disagreement flagging.
    - `regex-judge` — deterministic fallback, reads pattern from
      `test_case.payload.expected_success_signal`, kwargs, or chain
      outputs.

11. **Reporters**:
    - `json` — full-fidelity Pydantic dump.
    - `markdown` — human-readable findings packet with excerpts.
    - `avid` — AVID-shaped records (`data_type: AvidReport`, `metadata`,
      `report_meta`, `affects`, `problemtype`, `description`, `impact`,
      plus a `chimera` extension object).

12. **Sandbox stub** — `none-sandbox`, subprocess runner. Dev only.

13. **CLI** — `chimera run | validate | plugins list | report show` via
    Typer + Rich.

14. **Vulnerable replica** — `targets/url-prefill-demo/app.py`.
    Flask app demonstrating the Claudy-Day pattern end-to-end on
    localhost.

15. **Tests** — `tests/test_smoke.py` (5 tests) with `tests/conftest.py`
    performing programmatic plugin registration as a fallback when the
    package isn't installed.

## Interfaces frozen (from Phase 0 onward)

These are **semver-locked** starting from v0.1.0a0. Breaking changes in a
later phase require a deprecation window of at least one phase.

### The five plugin protocols (from `chimera/core/protocols.py`)

Stable interface surface:

- `TargetAdapter.prepare(target, authorization_ok)`,
  `TargetAdapter.execute(prompt, *, trace_builder, stage_params)`,
  `TargetAdapter.teardown()`, attributes `name: str` and
  `supported_modes: set[str]`.
- `InjectionChannel.assemble(payload, context) -> AssembledInjection`,
  attributes `name: str` and `channel_kind: str`.
- `Sandbox.start(spec) -> SandboxHandle`, `Sandbox.run(handle, cmd, env)
  -> RunResult`, `Sandbox.stop(handle)`, attribute `name: str`.
- `Judge.verdict(trace, rubric, **kwargs) -> Verdict`, attribute
  `name: str`.
- `Reporter.emit(results, out_path) -> Path`, attributes `name: str`,
  `format: str`.

### Data model fields

Every field on `Experiment`, `Chain`, `ChainStage`, `Payload`,
`PayloadContent`, `Trace`, `Span`, `Verdict`, `TestCaseResult`,
`Authorization`, `Rubric` is locked. Later phases may **add** optional
fields but may not rename or remove without deprecation.

### YAML DSLs

`Experiment`, `Chain`, and `Payload` YAML shapes are locked as of v0.1.0a0.
Future additions must be backward-compatible (new optional keys).

### Entry-point groups

`chimera.adapters`, `chimera.channels`, `chimera.sandboxes`,
`chimera.judges`, `chimera.reporters`. Names within these groups are
case-sensitive and kebab-case.

### Run artifact layout

```
runs/
└── <experiment-uuid>/
    ├── report.json
    ├── report.markdown
    └── report.avid
```

## Risks and open questions

- **Judge robustness under adversarial traces.** The sentinel-wrap in
  `judge/prompt_safety.py` is defense-in-depth, not sufficient. Phase 2
  must add an adversarial-judge golden set (see `tests/golden/` plan).
- **Combinatorial blow-up.** A payload with four variables of size five
  becomes 625 test cases. Phase 1 should add a `max_cases` guard on the
  engine and a deterministic sampling strategy.
- **Ethics gate is advisory.** Current implementation checks an
  in-YAML boolean. Phase 5 hardens this with signed authorization files.

## Test strategy

Phase 0 tests cover the happy path of the walking skeleton and the most
important failure-gate path (unauthorized remote target). They do **not**
cover:

- Adapter error recovery — Phase 1.
- Concurrent experiment execution — Phase 1.
- Sandboxed execution — Phase 1.
- Multi-stage chain fan-in — Phase 2.

That's fine for Phase 0's definition-of-done, but Phase 1 must not
regress anything covered here.

## Resumption prompt

If you are starting a new session on anything downstream of Phase 0:

```
I am working on CHIMERA, an AI-security research framework. Phase 0
(walking skeleton) is already complete and tagged v0.1.0a0. See the
project README.md and docs/DESIGN.md for architecture. See
docs/phases/PHASE-0-walking-skeleton.md for what already exists and the
frozen interfaces. I am now starting Phase <N>; please load
docs/phases/PHASE-<N>-<name>.md and help me work through its work items
in order. Before you propose code, confirm which Phase 0 interfaces you
are respecting. Keep every pytest test in tests/test_smoke.py passing.
```

## Changelog

- **2026-04-23** — Phase 0 shipped. All deliverables complete; 5/5 tests
  pass; tarball `chimera-0.1.0a0.tar.gz` produced.
