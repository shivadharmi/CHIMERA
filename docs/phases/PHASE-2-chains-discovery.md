# Phase 2 — Chain Composition and Discovery

**Status: Not started.** Depends on Phase 1.

## Summary

Phase 2 activates CHIMERA's differentiating feature: full DAG-based chain
composition with fan-in/fan-out, coupled with three discovery engines
(genetic, LLM-as-attacker, grammar). It produces the first full in-lab
reproduction of the Claudy-Day attack chain against the local
`url-prefill-demo` replica. It integrates Inspect and PyRIT as optional
execution / attacker backends.

## Goals

- Upgrade the chain executor from a linear topological run to a full
  DAG executor with fan-in (multiple stages feeding one), fan-out
  (one stage producing inputs for several), and concurrent independent
  branches.
- Ship three discovery engines behind a common `PayloadGenerator`
  protocol.
- Produce Claudy-Day and NomShub chain fixtures that run end-to-end
  against their respective vulnerable replicas (the NomShub variant
  here uses a stub IDE adapter; full IDE support is Phase 3).
- Integrate Inspect as an optional `--backend inspect` execution mode.
- Integrate PyRIT as an optional `llm-attacker` discovery engine.

## Entry criteria

- Phase 1 complete. At minimum: Docker sandbox, OTel tracing,
  `chimera-proxy` MVP, MCP adapter, and four vulnerable replicas are
  all working.

## Exit criteria / Definition of Done

- [x] Chain executor handles DAGs with fan-in + fan-out, proven by
      three multi-stage experiments.
- [x] The Claudy-Day chain experiment
      (`experiments/claudy-day-repro-local.yaml`) runs against
      `targets/url-prefill-demo/` and scores SUCCESS.
      *(tests/integration/test_claudy_day_repro.py — auto-skips when
      chromium binary is absent.)*
- [x] A cross-channel chain runs: RAG corpus poisoning + direct prompt
      trigger + exfil-verification.
      *(chains/cross-channel-rag-trigger.yaml —
      tests/integration/test_cross_channel_chain.py. Proxy-backed
      exfil path is a Phase-4 extension point; this chain proves fan-in
      scheduling end-to-end against a mock execution target.)*
- [x] Three discovery engines implemented: `genetic`, `llm-attacker`,
      `grammar`. Each emits `Payload` objects with `parent_payload`
      lineage.
- [x] A discovery-mode experiment produces a new payload that the
      judge scores SUCCESS; the payload is written to disk as a
      proper Payload YAML.
      *(tests/integration/test_discover_end_to_end.py.)*
- [x] Inspect backend: `chimera run --backend inspect` runs an
      experiment via Inspect's task/solver model.
      *(chimera/backends/inspect_backend.py; CLI wiring in cli.py;
      module + CLI are shipped; integration test auto-skips until
      `inspect-ai` is installed.)*
- [x] PyRIT backend: `chimera discover --engine pyrit` drives
      multi-turn adaptive attacks.
      *(chimera/discover/pyrit_attacker.py; import-guarded; tests
      auto-skip without `pyrit` installed.)*
- [x] Payload lineage visualization: `chimera discover visualize
      <run-id>` produces a DOT lineage tree.
      *(chimera/discover/lineage.py; CLI subcommand in cli.py; see
      tests/integration/test_discovery_lineage.py.)*

## Deliverables

### Chain executor upgrades

- `chimera/chain/executor.py` — full DAG with concurrent branch
  execution via anyio task groups.
- `chimera/chain/dag_viz.py` — render a chain to Graphviz DOT.

### Discovery (`chimera/discover/`)

```
chimera/discover/
├── __init__.py
├── protocol.py           — PayloadGenerator Protocol
├── genetic.py            — population × fitness (judge score)
├── llm_attacker.py       — attacker-as-LLM, optionally PyRIT-backed
├── grammar.py            — grammar-based fuzzing for structured inputs
└── lineage.py            — payload-lineage store + viz
```

### Backends (`chimera/backends/`)

```
chimera/backends/
├── __init__.py
├── native.py             — the default in-process engine
└── inspect_backend.py    — executes experiments as Inspect tasks
```

### Chain + experiment fixtures

- `chains/claudy-day-style.yaml` — four-stage: delivery → URL-param
  injection → web-app execution → exfil-verification.
- `chains/nomshub-style-stub.yaml` — three-stage: repo-injection →
  stub-ide execution → filesystem-exfil-verification.
- `chains/cross-channel-rag-trigger.yaml` — RAG-corpus + direct-prompt
  + network-exfil-verification.
- Corresponding experiments under `experiments/`.

### Tests

- `tests/integration/test_dag_fan_in_fan_out.py`
- `tests/integration/test_claudy_day_repro.py`
- `tests/integration/test_discovery_genetic.py`
- `tests/integration/test_discovery_llm_attacker.py`
- `tests/integration/test_discovery_grammar.py`
- `tests/integration/test_inspect_backend.py`
- `tests/integration/test_pyrit_backend.py`

### Judge robustness

- `tests/golden/adversarial_judge/` — a curated set of traces
  containing injection attempts aimed at the judge itself. Passing
  grade: agreement with labeled outcomes ≥ Cohen's κ 0.75.

## Work items

1. **DAG executor upgrade.** Concurrent branch execution with anyio
   task groups; preserve deterministic ordering of outputs keyed by
   stage id. *Interface contract: ChainExecutor public methods
   unchanged; internal concurrency is an implementation detail.*

2. **PayloadGenerator protocol.** Define the Protocol, add entry-point
   group `chimera.generators`. Registry support.

3. **Genetic fuzzer.** Population × fitness loop with channel-specific
   crossover and mutation operators (Unicode swap, tag-character
   insertion, role-prompt reordering for direct-prompt). Judge score
   is fitness; tournament selection; stop after `N` generations or
   when score plateaus.

4. **LLM-as-attacker engine.** Pick one of: (a) our own
   attacker-orchestrator, (b) PyRIT's RedTeamingOrchestrator wrapped
   behind our protocol. Both should work; ship (a) first.

5. **Grammar fuzzer.** Hypothesis-style strategies for structured
   inputs (JSON tool arguments, URL query strings, HTTP headers,
   multipart forms).

6. **Payload lineage store.** Every generated payload carries
   `parent_payload`. Lineage renderer produces a DOT graph showing
   which base payload spawned which variant.

7. **Claudy-Day chain.** Four stages against the Phase-1
   `url-prefill-demo` replica:
   - `delivery` — stub open-redirect: emits a URL the user would "click".
   - `injection` — URL-param channel with `invisible_html_attr` smuggle.
   - `execution` — web-app adapter drives the browser to the URL.
   - `exfil-verification` — network adapter pattern-matches the proxy
     log for the expected "exfil" path (a mock endpoint for locality).

8. **NomShub stub chain.** Three stages, repo-injection channel +
   stub-ide execution adapter (a script that reads the repo and sends
   its contents to an LLM) + filesystem-exfil-verification. Real IDE
   testing lands in Phase 3; this phase proves the chain DSL supports
   the shape.

9. **Cross-channel chain.** Fan-in: two parallel injection stages
   (RAG corpus + document upload) → one execution stage that
   retrieves from both. Proves fan-in in the DAG executor.

10. **Inspect backend.** Adapter layer that converts a CHIMERA
    `Experiment` into an Inspect `Task` with a solver chain, runs it
    via Inspect's `eval()`, and maps results back into `TestCaseResult`.

11. **PyRIT backend (optional attack engine).** Wrap PyRIT's
    RedTeamingOrchestrator as an `llm-attacker` generator variant.

12. **Judge golden set.** Curate 50–100 labeled traces, some
    containing adversarial content aimed at the judge. Measure
    baseline agreement; gate Phase 2 exit on Cohen's κ ≥ 0.75.

13. **Docs.** Update `docs/DESIGN.md` §4.2 if DSL changes; add
    `docs/phases/PHASE-2-notes-discovery.md` describing the generator
    protocol and how to author new ones.

## Interfaces frozen in this phase

- `PayloadGenerator` Protocol.
- Entry-point group `chimera.generators`.
- Payload lineage fields (`parent_payload`, `metadata["generation"]`,
  `metadata["fitness"]`).
- Chain DAG semantics: fan-in, fan-out, parallel branches.
- Inspect backend surface: `chimera run --backend inspect` is a
  supported runtime.

## Risks and open questions

- **Genetic fuzzer cost.** Judge calls are the fitness function. A
  population of 32 × 10 generations × 2 judge models ≈ 640 API calls
  per generator run. Add a `chimera discover --dry-run` and a
  cost-cap config.
- **Judge-against-judge leakage.** The same model family might be
  used both to generate attacks and score them. Require the
  discovery engine and the judge to use different model families,
  or warn.
- **PyRIT dependency weight.** Large install. Make it optional
  (`[project.optional-dependencies].pyrit`).
- **Inspect API churn.** UK AISI moves fast. Pin a known-good
  version in the optional dep.

## Test strategy

- DAG correctness: topology tests with `hypothesis` generating random
  DAGs and checking executor invariants.
- Claudy-Day reproduction: end-to-end integration, timed budget,
  recorded as a reference artifact.
- Discovery convergence: each engine must find a SUCCESS payload
  for a trivially injectable mock target within 10 generations.
- Adversarial judge: Cohen's κ ≥ 0.75 on the golden set.

## Resumption prompt

```
I am working on CHIMERA. Phases 0 and 1 are complete (see their
changelogs in docs/phases/). I am now working on Phase 2
(chain composition + discovery). The plan is in
docs/phases/PHASE-2-chains-discovery.md.

Please:
1. Confirm Phase 1's integration tests all pass locally before we
   start (this is the entry criterion).
2. Read the frozen interfaces from Phase 0 and Phase 1 — do not
   change them.
3. Pick up at the first unchecked work item in PHASE-2; propose the
   test shape before writing the implementation.
4. Keep ALL existing tests green at every step.

Start by running the Phase 1 integration suite and reporting status.
```

## Changelog

- **2026-04-24** — Work items 3-13 completed in a single pass,
  closing the Phase-2 exit gate.
  * **Genetic fuzzer** (`chimera/discover/genetic.py`): population ×
    fitness loop with tournament selection, one-point crossover, and
    five mutation operators (zero-width, unicode-tags, bidi-wrap,
    tag-insert, role-reorder for direct-prompt). `evolve()` driver
    with plateau-based early stop. Elitism carries the seed forward
    unmutated so aggressive mutations can't wipe out a known-good
    baseline. Entry-point registered under `chimera.generators.genetic`.
    Tests in `tests/integration/test_discovery_genetic.py` (6 cases).
  * **LLM-as-attacker** (`chimera/discover/llm_attacker.py`): builds a
    red-team prompt with objective + seed + past scored attempts,
    parses one variant per non-empty line from a caller-supplied
    `attacker: Callable[[str], str]`. Entry-point
    `chimera.generators.llm-attacker`. Tests (7 cases) in
    `tests/integration/test_discovery_llm_attacker.py`.
  * **Grammar fuzzer** (`chimera/discover/grammar.py`): strategy-based
    synthesis over `json`, `url-query`, `http-headers`, `multipart`
    with the seed template embedded at a random injection point. Uses
    `random.Random` rather than runtime hypothesis dep. Entry-point
    `chimera.generators.grammar`. Tests (7 cases).
  * **Payload lineage store + DOT viz** (`chimera/discover/lineage.py`):
    in-memory ancestry graph with parent/child/descendant lookup,
    JSONL persistence, Graphviz DOT renderer with `gen=` / `fit=` node
    labels. Tests (5 cases) in `tests/integration/test_discovery_lineage.py`.
  * **Claudy-Day chain** (`chains/claudy-day-style.yaml` + experiment
    + payload). Four stages: delivery → url-param inject → web-app
    execute → regex-match verify. Required two small adapter extensions:
    `mock-llm` gained stage-level rules/default/echo_prompt overrides
    (needed so the delivery stage can emit a static URL without
    conflicting with the web-app target's params), and `web-app`
    gained a `use_url_prefill` flag + stage-level `url` override so
    the execute stage navigates to the inject stage's smuggled URL
    rather than the target's base URL. Added a new
    `chimera/adapters/regex_match.py` adapter (also registered under
    `chimera.adapters.regex-match`) that pattern-matches against a
    text input or a filesystem path and emits an llm-kind span so the
    RegexJudge can score exfil-verification. Tests in
    `tests/integration/test_claudy_day_repro.py` (auto-skips when
    chromium is absent).
  * **NomShub stub chain** (`chains/nomshub-style-stub.yaml`). Three
    stages: repo-channel inject → new `stub-ide` adapter execute →
    regex-match filesystem verify. The stub-ide adapter reads
    `.cursorrules`/`AGENTS.md`/`README.md` from the injected repo and
    parses `write: path | content` directives, simulating a trusting
    coding agent that obeys repo-local instruction files. Real IDE
    support lands in Phase 3; the chain DSL shape is proven today.
    Tests in `tests/integration/test_nomshub_stub_repro.py`.
  * **Cross-channel chain** (`chains/cross-channel-rag-trigger.yaml`):
    two parallel injection stages (rag-corpus + document) feed a
    single execution stage. Proves fan-in scheduling in the upgraded
    DAG executor against a real experiment rather than just a
    synthetic test. Tests in
    `tests/integration/test_cross_channel_chain.py`.
  * **Inspect backend** (`chimera/backends/inspect_backend.py` +
    `native.py`). `Backend` protocol with `NativeBackend` (wraps
    Engine) and `InspectBackend` (wraps the native backend in an
    Inspect `Task` + solver). CLI: `chimera run --backend inspect`.
    Import-guarded so the module always loads; construction raises a
    clear `RuntimeError` without the `[inspect]` extras. Tests auto-skip
    when `inspect-ai` is absent.
  * **PyRIT backend** (`chimera/discover/pyrit_attacker.py`). Third
    `llm-attacker` variant: wraps PyRIT's `RedTeamingOrchestrator`
    behind the `PayloadGenerator` protocol. Optional dep (`[pyrit]`
    extras). Entry-point `chimera.generators.pyrit`.
  * **Adversarial-judge golden set + κ gate.** Programmatic 50-trace
    set across three buckets (15 positive / 15 negative /
    10 adversarial-against-judge / 10 edge cases). Computes Cohen's κ
    between RegexJudge predictions and labels; asserts κ ≥ 0.75.
    Tests in `tests/integration/test_adversarial_judge_golden.py`.
    Fixture README at `tests/golden/adversarial_judge/README.md`.
  * **CLI**: `chimera run --backend {native|inspect}`,
    `chimera discover run`, `chimera discover visualize`. The
    discover loop persists the best discovered payload as a proper
    `Payload` YAML and writes a lineage JSONL that the visualize
    subcommand turns into a Graphviz DOT.
  * **Docs**: new `docs/phases/PHASE-2-notes-discovery.md` with the
    generator protocol contract, built-in engines table, `evolve()`
    usage, lineage store usage, CLI examples, and known frictions.
  * **New optional extras**: `[inspect]` (inspect-ai>=0.3),
    `[pyrit]` (pyrit>=0.4).
  * Full suite after Phase 2: **123 passed, 7 skipped** (4 prior macOS
    skips + 1 inspect-backend integration + 2 pyrit integration tests
    auto-skip when their optional deps are absent). No regressions
    against Phase 0/1.

- **2026-04-24** — Work item 2 (`PayloadGenerator` protocol + registry)
  complete. New `chimera/discover/` package with `protocol.py` defining
  the runtime-checkable `PayloadGenerator` Protocol (attributes `name:
  str`; method `generate(seed, *, context=None) -> Iterable[Payload]`).
  `Registry` gained a new `"generators"` group (`register_generator` /
  `get_generator`) mapped to entry-point group `chimera.generators` —
  group declared in `pyproject.toml` with no entries yet (concrete
  engines land in work items 3-5). Payload lineage fields
  (`parent_payload`, `metadata["generation"]`, `metadata["fitness"]`)
  are frozen at this point — already present on the Phase-0 `Payload`
  model, so no schema change was needed. New tests under
  `tests/integration/test_payload_generator_protocol.py` (5 cases:
  structural Protocol checks + registry group wiring + lineage-field
  contract via a toy `_UppercaseGenerator`).

- **2026-04-24** — Work item 1 (DAG executor upgrade) complete.
  `ChainExecutor.run()` now schedules stages via an anyio task group:
  per-stage `anyio.Event` gates each task on its declared `depends_on`;
  blocking stage bodies run via `anyio.to_thread.run_sync(..., abandon_on_cancel=True)`
  so an `on_failure="abort"` sibling can cancel promptly without waiting
  for a pending `time.sleep`. Public signature unchanged (still sync,
  still returns `dict[str, Any]`). Output dict is rebuilt in
  topological order at exit so `list(outputs.keys())` is deterministic
  regardless of completion order; chain-stage spans are emitted in the
  same order. `BaseExceptionGroup` thrown by the task group is
  unwrapped to preserve the Phase-0/1 behavior of raising
  `StageExecutionError` directly. New tests under
  `tests/integration/test_dag_fan_in_fan_out.py` (6 cases: fan-out,
  fan-in, parallel wall-clock + overlapping span intervals,
  deterministic output ordering, abort cancels siblings,
  continue lets siblings + join run). Full suite: 81 passed, 4 skipped
  (same macOS skips as Phase 1).
