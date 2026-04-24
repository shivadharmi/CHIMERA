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

- [ ] `chimera.notebook` module: a Jupyter widget that takes a run
      directory and renders a browsable trace explorer with per-span
      drill-down, prompt/response side-by-side, and judge-rationale
      surfacing.
- [ ] `chimera/discover/coverage.py` implementing coverage-guided
      discovery using at least one of: tool-call coverage metric,
      logprob-based surprise metric, trace-span coverage metric.
- [ ] Bundled experiments in `experiments/benchmarks/`:
      - `agentdojo/*.yaml` that delegates into AgentDojo's own
        environments.
      - `injecagent/*.yaml` driving the 1054-case InjecAgent suite.
      - `agentharm/*.yaml` for capability-harm measurement.
- [ ] `chimera diff <run-id-a> <run-id-b>` outputs a regression table.
- [ ] `chimera report publish --avid <run-id>` pushes records to AVID
      (scoped by `authorization.disclosure_policy`).
- [ ] All prior tests remain green.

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

*(Append as work items complete.)*
