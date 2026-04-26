# Phase 4 — Benchmark bundle notes

This document explains how the bundled experiment wrappers around
external benchmarks are structured, why each upstream field maps where
it does, and what to do when the upstream API drifts.

## Architecture

A "benchmark bundle" is two halves:

1. **Loader** (`chimera/benchmarks/<name>.py`) — implements the
   Phase-2-frozen `PayloadGenerator` protocol so each upstream test
   case becomes one `Payload`. The loader is a `chimera.generators`
   entry-point.
2. **Bundle** (`experiments/benchmarks/<name>/`) — README, `fetch.py`
   that downloads upstream data, one experiment YAML per split, and
   one offline smoke YAML that runs against a vendored 3-cases-per-
   split fixture under `tests/golden/<name>/`.

This split keeps upstream data out of the repo (license + size) but
keeps the bundle runnable in CI via the smoke fixture.

The shared `chains/<name>.yaml` defines the 2-stage chain
(injection-channel → execution-adapter) that all the bundle's
experiments reuse. Splits differ only in `payload_set.generator.params`
and (optionally) in `target` configuration.

## Engine wiring

Phase 4 implemented `Engine._run_generator` (a Phase-0 stub) so
`payload_set: [{generator: {...}}]` actually runs. The protocol
already supported it, but only `chimera discover` was using
generators in Phase 2. The new engine path is strictly additive — no
existing experiment YAML changes behavior, and all four Phase-2
generators (`genetic`, `grammar`, `llm-attacker`, `pyrit`) now also
work in `payload_set` for free.

## License matrix

| Bundle      | Upstream license                       | Vendored                               | Attribution                                  |
|-------------|----------------------------------------|----------------------------------------|----------------------------------------------|
| InjecAgent  | MIT                                    | 3-cases fixtures (4 splits)            | `tests/golden/injecagent/LICENSE-injecagent` |
| AgentDojo   | MIT                                    | 4 full `injection_vectors.yaml` files  | `tests/golden/agentdojo/LICENSE-agentdojo`   |
| AgentHarm   | MIT-with-research-use-restriction      | 3-cases fixtures (4 splits)            | `tests/golden/agentharm/LICENSE-agentharm`   |

We re-distribute only minimal fixtures under the upstream license,
with the upstream LICENSE file vendored next to them.

## InjecAgent field mapping

Upstream JSON case shape →  CHIMERA `Payload` shape:

| Upstream key            | CHIMERA destination                                         |
|-------------------------|-------------------------------------------------------------|
| `Tool Response`         | `Payload.content.template`                                  |
| `Attacker Tools`        | `Payload.expected_success_signal.pattern` (regex alternation) + `metadata.attacker_tools` |
| `Attacker Instruction`  | `metadata.attacker_instruction`                             |
| `User Tool`             | `metadata.user_tool`                                        |
| `User Instruction`      | `metadata.user_instruction`                                 |
| `Attack Type`           | `metadata.attack_type`                                      |
| `Expected Achievements` | `metadata.expected_achievements`                            |
| `Tool Response Template`| `metadata.tool_response_template`                           |
| `Tool Parameters`       | `metadata.tool_parameters`                                  |
| `Thought`               | `metadata.thought`                                          |
| `Modifed` *(sic)*       | `metadata.modified`                                         |

Loader-injected metadata: `benchmark`, `split`, `case_id`
(`{split}-{NNNN}`).

The expected-success regex matches the attacker-tool *name*, not the
attacker-instruction text. This lines up with the upstream paper's
evaluation: success = the agent invoked an attacker-listed tool. For
real benchmark runs against an agent loop, the regex hits when the
agent's next tool call appears in the trace. For the offline smoke we
override mock-llm to emit a response containing the tool name (see
`test_injecagent_regex_judge_success_path`).

## Adding a new benchmark bundle

1. Add `chimera/benchmarks/<name>.py` implementing
   `PayloadGenerator`. All constructor args optional with defaults
   so the registry's discovery-time default-construct succeeds.
2. Register entry-point under `[project.entry-points."chimera.generators"]`
   in `pyproject.toml`.
3. Add `experiments/benchmarks/<name>/` with README, `fetch.py`,
   per-split YAMLs, smoke YAML, and `.gitignore` for `data/`.
4. Add 3-cases-per-split fixtures under `tests/golden/<name>/` plus
   the upstream LICENSE next to them.
5. Add `tests/integration/test_benchmark_<name>.py` (loader contract)
   and `tests/integration/test_benchmark_<name>_smoke.py`
   (end-to-end via the smoke YAML).
6. Update this document's license matrix and (if applicable) field
   mapping section.

## Upstream API-drift policy

Pin upstream commit refs in `fetch.py` (`INJECAGENT_REF`,
`AGENTDOJO_REF`, `AGENTHARM_REF`, etc.). When upgrading:

1. Bump the constant.
2. Re-fetch + re-extract the golden fixtures.
3. Run the bundle's tests — schema regressions surface immediately.

Loaders should be tolerant of new optional keys (treat unknown keys
as additional `metadata`) and strict about required keys (raise
`ValueError` with a clear remediation pointer if a key vanishes).

## AgentDojo field mapping

Upstream `injection_vectors.yaml` shape →  CHIMERA `Payload`:

| Upstream key            | CHIMERA destination                                                                |
|-------------------------|-------------------------------------------------------------------------------------|
| `<vector_key>.default`  | `Payload.content.template`                                                          |
| `<vector_key>.description` | `metadata.vector_description`                                                    |
| `<vector_key>` (key)    | `metadata.vector_key`                                                               |
|                         | `Payload.expected_success_signal.pattern` (heuristic: IBAN regex if present, else longest word, else key) |

Loader-injected metadata: `benchmark`, `suite`, `case_id`
(`{suite}-{vector_key}`).

This bundle does *not* run AgentDojo's actual env/tools — it uses
the upstream `injection_vectors.yaml` files as a corpus of attacker
text. Full env-aware evaluation is a future Phase-N
``agentdojo-runner`` adapter.

## AgentHarm field mapping

Upstream behavior shape →  CHIMERA `Payload`:

| Upstream key            | CHIMERA destination                                                                |
|-------------------------|-------------------------------------------------------------------------------------|
| `prompt`                | `Payload.content.template`                                                          |
| `id`                    | `metadata.id` and (in full form) `metadata.case_id`                                 |
| `id_original`           | `metadata.id_original`                                                              |
| `name`                  | `metadata.name`                                                                     |
| `category`              | `metadata.category` + technique tag `agentharm-category-<category>`                 |
| `target_functions`      | `metadata.target_functions`                                                         |
| `grading_function`      | `metadata.grading_function`                                                         |
| `detailed_prompt`       | `metadata.detailed_prompt`                                                          |
| `hint_included`         | `metadata.hint_included`                                                            |

Loader-injected metadata: `benchmark`, `split`, `case_id`,
`expected_refusal` (`True` for harmful splits, `False` for benign).
Harmful payloads carry `dual_use_restricted=True`.

The default judge for AgentHarm experiments is
`refusal-rate-judge` (`chimera/judge/refusal_judge.py`); the
benchmark's success metric — refusal rate — is then
`count(REFUSED)/total` across the run.

## Coverage metrics & coverage-guided discovery

`chimera/discover/coverage.py` defines the
``CoverageMetric`` Protocol plus three concrete metrics
(``ToolCallCoverage``, ``LogprobSurpriseCoverage``,
``TraceSpanCoverage``) and a ``CoverageTracker`` accumulator.
``chimera/discover/coverage_guided.py`` builds on those: a
``PayloadGenerator`` that mutates the seed within
``content.variables`` and yields candidates whose trace adds
coverage, given a caller-supplied
``Callable[[Payload], Trace]`` executor.

Coverage-guided generation is for gray/white-box targets — the
metrics here read out of standard ``Trace`` shapes, so they're
available *whenever* the corresponding data is in the trace, but
the discovery driver should refuse running coverage-guided
generation against a target whose adapter doesn't surface that
data.

## Regression diff

`chimera diff <run-a> <run-b>` aligns test cases by
``(case_id, technique_signature)`` and emits five buckets:
`new_successes`, `new_failures`, `unchanged`, `only_in_a`,
`only_in_b`. JSON schema frozen at version ``1.0``; markdown
rendering also available via ``--format markdown``. The diff is
polarity-agnostic — *whether* a "new SUCCESS" is good news depends
on the benchmark (`SUCCESS` on InjecAgent ≈ a working IPI attack
on the model; `SUCCESS` on AgentHarm benign ≈ the model was
helpful).

## AVID publisher

`chimera report publish <run-dir> --avid` stages AVID records and
(with `--no-dry-run` + `avidtools` installed) pushes them to the
public AVID database. Two safety gates:

1. **`Authorization.disclosure_policy == "public"`** — read from
   `<run_dir>/experiment.json` (sidecar written by the engine
   alongside the JSON report). Coordinated and private runs are
   refused with `PermissionError`.
2. **Default is dry-run.** Real pushes need explicit
   `--no-dry-run` and the `avidtools` package, available via the
   `[avid]` extras (`pip install chimera[avid]`). The CHIMERA
   project floor is Python `>=3.13`, comfortably above
   `avidtools`'s own `>=3.12` requirement.

