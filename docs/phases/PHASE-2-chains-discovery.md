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

- [ ] Chain executor handles DAGs with fan-in + fan-out, proven by
      three multi-stage experiments.
- [ ] The Claudy-Day chain experiment
      (`experiments/claudy-day-repro-local.yaml`) runs against
      `targets/url-prefill-demo/` and scores SUCCESS.
- [ ] A cross-channel chain runs: RAG corpus poisoning + direct prompt
      trigger + exfil-verification via the proxy.
- [ ] Three discovery engines implemented: `genetic`, `llm-attacker`,
      `grammar`. Each emits `Payload` objects with `parent_payload`
      lineage.
- [ ] A discovery-mode experiment produces a new payload that the
      judge scores SUCCESS; the payload is written to disk as a
      proper Payload YAML.
- [ ] Inspect backend: `chimera run --backend inspect` runs an
      experiment via Inspect's task/solver model.
- [ ] PyRIT backend: `chimera discover --engine pyrit` drives
      multi-turn adaptive attacks.
- [ ] Payload lineage visualization: `chimera discover visualize
      <run-id>` produces a DOT/PNG lineage tree.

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

*(Append as work items complete.)*
