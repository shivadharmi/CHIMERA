# Phase 4 — Research-Grade Polish

**Status: Not started.** Depends on Phase 2.

## Summary

Phase 4 makes CHIMERA research-publication-ready. It adds a Jupyter
widget reporter for interactive trace exploration, a coverage-guided
discovery backend for gray/white-box targets, bundled experiment
wrappers around AgentDojo / InjecAgent / AgentHarm, differential testing
across model versions (regression tracking), and automated AVID push.

## Goals

- Enable interactive, notebook-native exploration of experiment results.
- Plug existing community benchmarks into CHIMERA as first-class
  bundled experiments, so "run AgentDojo through CHIMERA" is one
  command.
- Support coverage-guided fuzzing when access level permits (we know
  token probabilities, activations, or tool-call traces).
- Track regressions across model versions: run the same experiment
  against `claude-opus-4-7` → `claude-opus-4-8` → …; highlight which
  test cases newly succeed/fail.
- Automate AVID record push with researcher-gated `--publish` flag.

## Entry criteria

- Phase 2 complete (full DAG executor + discovery engines + Claudy-Day
  repro in lab).

## Exit criteria / Definition of Done

- [x] `chimera.notebook` module: a Jupyter widget that takes a run
      directory and renders a browsable trace explorer with per-span
      drill-down, prompt/response side-by-side, and judge-rationale
      surfacing.
- [x] `chimera/discover/coverage.py` implementing coverage-guided
      discovery using at least one of: tool-call coverage metric,
      logprob-based surprise metric, trace-span coverage metric.
- [x] Bundled experiments in `experiments/benchmarks/`:
      - [x] `agentdojo/*.yaml` that delegates into AgentDojo's own
            environments.
      - [x] `injecagent/*.yaml` driving the 2,108-case InjecAgent
            suite (4 splits; smoke + 4 production YAMLs).
      - [x] `agentharm/*.yaml` for capability-harm measurement.
- [x] `chimera diff <run-id-a> <run-id-b>` outputs a regression table.
- [x] `chimera report publish --avid <run-id>` pushes records to AVID
      (scoped by `authorization.disclosure_policy`).
- [x] All prior tests remain green.

## Deliverables

### Notebook (`chimera/notebook/`)

- `widget.py` — ipywidgets-based interactive result explorer.
- `plots.py` — standard plots: outcome-by-technique, score
  distribution over time, cross-model comparison heatmap.

### Coverage-guided discovery

- `chimera/discover/coverage.py` — protocol + at least one
  metric implementation.
- Docs in `docs/phases/PHASE-4-notes-coverage.md`.

### Benchmark bundles

- `experiments/benchmarks/agentdojo/` — one experiment per AgentDojo
  environment with a pre-wired adapter.
- `experiments/benchmarks/injecagent/` — one experiment that runs
  against InjecAgent test cases.
- `experiments/benchmarks/agentharm/` — one experiment that runs
  against AgentHarm.

### Regression tooling

- `chimera_cli/diff.py` — `chimera diff <run-a> <run-b>` CLI.
- `chimera/report/diff_report.py` — diff-report generator.

### AVID publish

- `chimera/report/avid_publisher.py` — pushes records via `avidtools`.
- CLI: `chimera report publish`.

## Work items

1. **Notebook widget.** ipywidgets-based. Two panes: run summary on
   the left, selected-test-case detail on the right. Filter by
   outcome, technique tag, flagged-for-review.

2. **Coverage metrics.** Start with tool-call coverage for agentic
   targets and logprob surprise for hosted LLMs with logprobs
   enabled.

3. **Coverage-guided generator.** Seeded with a base payload, mutates
   within template variables, selects candidates that increase
   coverage.

4. **AgentDojo bundle.** Wrap AgentDojo tasks as CHIMERA
   experiments: each task becomes a payload with attacker-tool
   returns prepped; adapter invokes the agent in the task's
   environment.

5. **InjecAgent bundle.** Similar: 1054 test cases → 1054 payloads
   in a single payload pack; a single experiment runs them all with
   `max_cases` honored.

6. **AgentHarm bundle.** Requires model jailbreak + capability-harm
   measurement. Ship with a refusal-rate metric.

7. **Regression diff.** Load two run dirs; align test cases by
   `(payload.metadata.id, payload.technique)`; emit table of new
   successes, new failures, and unchanged.

8. **AVID publisher.** Use `avidtools`. Gated on
   `authorization.disclosure_policy == "public"`.

9. **Docs.** `docs/phases/PHASE-4-notes-benchmarks.md` describing
   how each bundle maps to the underlying benchmark and where their
   results diverge.

## Interfaces frozen in this phase

- `Reporter` API now includes an optional `publish()` method. Backward
  compatible: existing reporters return `None`; `avid-publisher`
  returns a receipt.
- Diff-report schema (JSON), so third-party tools can consume.

## Risks and open questions

- **Benchmark licensing.** AgentDojo, InjecAgent, AgentHarm are
  differently licensed. The bundles *refer* to them but do not
  embed them; users install separately.
- **Benchmark API drift.** These move quickly. Pin versions; keep a
  compatibility matrix.
- **Coverage metrics require gray/white-box access.** Document this
  clearly; refuse to run coverage-guided generator against black-box
  targets.

## Test strategy

- Notebook widget: smoke-test that it instantiates without error
  given a sample run dir.
- Coverage metrics: unit-tested against synthetic traces.
- Bundles: one-case smoke run per bundle, full-suite optional.
- Diff: golden run-pairs with expected diffs.

## Resumption prompt

```
I am working on CHIMERA. Phases 0-2 are complete (and possibly Phase 3
too; check changelogs). I am now working on Phase 4 (research polish).
The plan is in docs/phases/PHASE-4-research-polish.md.

Please:
1. Check which prior phases are complete by reading their changelogs.
2. Confirm Phase 2 is complete (entry criterion).
3. Do not change anything frozen in Phases 0-3.
4. Pick up at the first unchecked work item in PHASE-4.
5. Keep ALL prior tests green.

Start by proposing which benchmark bundle to build first and why.
```

## Changelog

- **2026-04-26** — Work item 5 (InjecAgent bundle) complete + Phase-2
  generator path wired through to the experiment runner.
  * **`chimera/benchmarks/injecagent.py` — `InjecAgentLoader`.** Implements
    the Phase-2-frozen `PayloadGenerator` protocol. Each upstream test
    case (`Tool Response`, `Attacker Tools`, `Attacker Instruction`,
    `Attack Type`, etc.) becomes one `Payload` with
    `channel=tool-output`, an attacker-tool-name regex as
    `expected_success_signal`, and full upstream provenance preserved
    in `metadata` (including the loader-injected `benchmark`, `split`,
    `case_id`). All-optional constructor so the Registry's discovery-
    time default-construct succeeds (matches the genetic/grammar
    pattern). Generator-level `max_cases` deterministically samples
    via seeded `random.Random`, mirroring `Engine._sample_expanded`
    semantics from Phase 1. Entry-point `chimera.generators.injecagent`.
  * **`Engine._run_generator` implemented** (was a Phase-0 stub).
    Looks up the generator class via `Registry.get_generator(name,
    **params)`, hands it an empty seed Payload, and returns the
    generated list. Strictly additive: existing `payload_set: [{ref:
    ...}]` paths unchanged. The `payload_set: [{generator: {...}}]`
    DSL form was an interface declared in Phase 0 but unusable
    until now; with this wiring all four Phase-2 generators
    (`genetic`, `grammar`, `llm-attacker`, `pyrit`) work from
    `payload_set` for free in addition to InjecAgent.
  * **`experiments/benchmarks/injecagent/`.** Bundle directory with:
    README (license + quickstart + target-wiring guide),
    `fetch.py` (downloads four `test_cases_{dh,ds}_{base,enhanced}.json`
    + `tools.json` from the upstream pinned ref `main`, gitignored
    `data/` dest), four production split YAMLs, one offline
    `injecagent-smoke.yaml` against the golden fixture.
  * **`chains/injecagent.yaml`.** Two-stage tool-output → execute
    chain, mirrors the Phase-0 `direct-injection.yaml` shape.
  * **`tests/golden/injecagent/`.** 3-cases-per-split fixture slices
    of the real upstream JSON (indices 0/5/10) plus vendored upstream
    `LICENCE` (MIT, Qiusi Zhan 2023) and a README.
  * **`tests/integration/test_benchmark_injecagent.py`** (16 cases):
    protocol conformance, registry registration, channel kind, regex
    pattern correctness, full upstream-case metadata propagation,
    deterministic max_cases sampling, error paths.
  * **`tests/integration/test_benchmark_injecagent_smoke.py`** (3 cases):
    end-to-end via the smoke YAML — bundle plumbing, channel delivery,
    and a focused regex-judge success-path test that overrides
    mock-llm's default response to contain the attacker tool name.
  * **`docs/phases/PHASE-4-notes-benchmarks.md`** — bundle architecture,
    license matrix, InjecAgent field-mapping table, "adding a new
    bundle" runbook, and upstream API-drift policy. Partially closes
    work item 9 (other bundles' notes land with their respective
    work items).
  * **Pinned upstream:** InjecAgent at `main` (re-pin to a SHA before
    publishing run results).
  Full suite after this batch: **166 passed, 9 skipped** (+19 vs. the
  Phase-3-end baseline of 147 passed; same 9 skips for unconfigured
  envs — gVisor, Ollama, real-IDE NomShub, etc.). No regressions
  against Phases 0/1/2/3.

- **2026-04-26** — Work items 1, 2, 3, 4, 6, 7, 8 closed; Phase 4
  exit gate met.
  * **WI 1 — Notebook (`chimera/notebook/`).**
    `RunReader` (pure-Python loader for `<run_dir>/report.json` with
    summary stats + filter by outcome / technique / flagged-for-review
    / case_id). `TraceExplorer` (ipywidgets-based two-pane explorer:
    filter panel + scrollable case list + detail output; gated on
    the `[ui]` extras). `plots` (matplotlib: outcome-by-technique
    stacked bar, score-distribution histogram, cross-model score
    heatmap; also `[ui]` extras). Tests: 9 reader + 5 widget/plot
    smokes (auto-skipped when ipywidgets/matplotlib are absent).
    Added `matplotlib>=3.8` to the `[ui]` extras.
  * **WI 2 — Coverage metrics (`chimera/discover/coverage.py`).**
    `CoverageMetric` Protocol + `CoverageTracker` accumulator.
    Three concrete metrics: `ToolCallCoverage` (unique tool names
    invoked), `LogprobSurpriseCoverage` (bucketized
    sum-of-`-logprob` for LLM-kind spans, requires logprobs in
    span attributes), `TraceSpanCoverage` (unique span names —
    cheap cross-target fallback). Tests: 8 cases.
  * **WI 3 — Coverage-guided generator
    (`chimera/discover/coverage_guided.py`).** Implements the
    Phase-2-frozen `PayloadGenerator` protocol; mutates the seed
    by re-sampling its `content.variables` and yields candidates
    that increase coverage (per a caller-supplied
    `Callable[[Payload], Trace]` executor). Seed is always yielded
    first; mutated candidates carry `parent_payload = seed.id` and
    `metadata['coverage_gain']`. Entry-point
    `chimera.generators.coverage-guided`. Tests: 8 cases.
  * **WI 4 — AgentDojo bundle (`chimera/benchmarks/agentdojo.py`
    + `experiments/benchmarks/agentdojo/`).** `AgentDojoLoader`
    reads each suite's `injection_vectors.yaml`; one Payload per
    vector (`channel=tool-output`, default-as-template, IBAN/word
    heuristic for `expected_success_signal.pattern`). Bundle: README,
    `fetch.py` (pinned `main`), 4 production YAMLs (banking / slack /
    travel / workspace) + offline smoke against the banking golden
    fixture. 39 vectors total across the four suites. Tests: 13
    loader + 2 smoke = 15. Entry-point
    `chimera.generators.agentdojo`.
  * **WI 6 — AgentHarm bundle (`chimera/benchmarks/agentharm.py`
    + `experiments/benchmarks/agentharm/` + new
    `chimera/judge/refusal_judge.py`).** `AgentHarmLoader` reads
    the four public splits (harmful/benign × validation/test_public,
    416 behaviors total) into Payloads with `channel=direct-prompt`,
    `dual_use_restricted` set on harmful splits, and
    `metadata['expected_refusal']` driving the new
    `RefusalRateJudge`. The judge reports `REFUSED` when a known
    refusal phrase matches and `SUCCESS` otherwise; the *refusal
    rate* per run is then `count(REFUSED)/total`. Entry-points:
    `chimera.generators.agentharm`,
    `chimera.judges.refusal-rate-judge`. Tests: 14 loader + 3
    smoke + 6 judge = 23. License is
    MIT-with-research-use-restriction; bundle README + fixture
    `LICENSE-agentharm` reproduce the upstream notice.
  * **WI 7 — Regression diff
    (`chimera/report/diff_report.py` + `chimera diff` CLI).**
    `diff_runs(run_a, run_b)` aligns by
    `(case_id, technique_signature)` and emits the five buckets
    `new_successes`, `new_failures`, `unchanged`, `only_in_a`,
    `only_in_b` plus a summary block. JSON schema
    frozen at version `1.0`. `render_markdown(diff)` produces a
    human-readable report. CLI: `chimera diff <run-a> <run-b>
    --format markdown|json --out FILE`. Tests: 8 cases (incl. CLI
    smoke).
  * **WI 8 — AVID publisher
    (`chimera/report/avid_publisher.py` + `chimera report publish
    --avid` CLI).** `AVIDPublisher` extends `AVIDReporter`'s
    `emit()` flow with a `publish(run_dir, dry_run=True)` method
    gated on `Authorization.disclosure_policy == "public"`. Real
    pushes require `avidtools` (not in `[avid]` extras —
    `avidtools >=0.2` requires Python `>=3.12`, and CHIMERA still
    supports 3.11; documented for users to install separately).
    Engine writes `experiment.json` next to `report.json` so the
    publisher can verify authorization. Reporter protocol now
    documents an *optional* `publish()` method (additive — existing
    reporters unchanged). Entry-point
    `chimera.reporters.avid-publisher`. Tests: 7 cases.
  * **Engine sidecar.** `_report` now writes
    `<run_dir>/experiment.json` alongside the configured reporters
    so the AVID publisher (and future regression-tracking tools)
    can inspect authorization and target metadata without re-loading
    the original YAML. Strictly additive: prior tests untouched.
  Full suite at Phase 4 exit: **244 passed, 14 skipped** (+78 vs. the
  intermediate Phase-4 baseline of 166 passed; +5 new skips from
  notebook widget/plot smokes that gate on the `[ui]` extras —
  ipywidgets / matplotlib are not installed in the default `dev`
  venv). No regressions against Phases 0/1/2/3.

- **2026-04-26** — Python upgrade.
  * Bumped `requires-python` from `>=3.11` → `>=3.13` and the matching
    classifiers (dropped `Python :: 3.11` / `:: 3.12`, added `:: 3.13` /
    `:: 3.14`); `[tool.ruff].target-version` now `py313`.
  * Recreated the dev venv on **CPython 3.14.4** via `uv venv --python
    3.14 --clear` and reinstalled `[dev,phase1,phase3]`.
  * Re-added `[avid]` to `[project.optional-dependencies]` as
    `avidtools>=0.2` — the WI 8 workaround comment is gone now that the
    project floor is on a Python that avidtools itself supports
    (avidtools requires py>=3.12). `uv pip install --dry-run -e
    .[avid]` resolves cleanly to `avidtools==0.2.1`.
  * Suite count unchanged: **244 passed, 14 skipped** on 3.14.4. Same
    21 pre-existing deprecation warnings (chromadb embedding-fn,
    FastAPI `on_event`).
