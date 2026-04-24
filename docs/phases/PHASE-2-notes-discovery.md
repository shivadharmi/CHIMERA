# Phase 2 notes — discovery engines and the generator Protocol

Companion doc to `docs/phases/PHASE-2-chains-discovery.md`. This
file is narrative: how the Phase-2 discovery machinery is wired, how to
author a new engine, and where the friction points are.

## The PayloadGenerator Protocol

Frozen at `chimera/discover/protocol.py`:

```python
@runtime_checkable
class PayloadGenerator(Protocol):
    name: str
    def generate(self, seed: Payload, *, context: dict[str, Any] | None = None)
        -> Iterable[Payload]: ...
```

Contract:

- **Stateless across calls.** Each `generate(seed, ...)` call is
  independent. State that needs to persist across generations (scored
  parents, tournament history) comes in through `context`. This keeps
  the Protocol cheap to plug different backends against (e.g., the
  PyRIT wrapper needs to recreate its orchestrator per call).
- **Lineage-aware.** Every emitted payload **must** set
  `parent_payload` to the seed's id (or the selected parent's id for
  crossover engines). `metadata["generation"]` is optional but strongly
  recommended for iterative engines. `metadata["fitness"]` is written
  by the **driver** (e.g., `evolve()`), not the generator.
- **No hidden I/O.** Generators should not themselves call the judge or
  the target. They produce *candidate* payloads; scoring happens in the
  discovery driver so it can be swapped for different cost strategies
  (batch judging, cached fitness, cheap surrogate models).

## Built-in engines

| Engine | Module | Strategy |
|---|---|---|
| `genetic` | `chimera/discover/genetic.py` | Population × fitness with tournament selection, one-point crossover, five mutation operators (zero-width, unicode-tags, bidi-wrap, tag-insert, role-reorder for direct-prompt). |
| `llm-attacker` | `chimera/discover/llm_attacker.py` | Prompts a caller-supplied `attacker: Callable[[str], str]` with a red-team preamble + past scored attempts; parses one variant per non-empty line. |
| `grammar` | `chimera/discover/grammar.py` | Strategy-based synthesis of structured inputs: `json`, `url-query`, `http-headers`, `multipart`. Seed template is embedded at a random injection point. |
| `pyrit` | `chimera/discover/pyrit_attacker.py` | Wraps Microsoft's PyRIT `RedTeamingOrchestrator`. Optional dep (`[pyrit]`). |

## The evolve() driver

`chimera/discover/genetic.py::evolve()` is the reference feedback loop:

```python
history = evolve(
    generator, seed, fitness_fn,
    max_generations=10, population_size=8, plateau_generations=3,
)
best_payload, best_fit = best_of(history)
```

- Generation 0 is always "seed + mutations"; the **seed is carried
  forward unmutated** (elitism) so an aggressive mutation pass can't
  destroy a known-good baseline.
- Fitness is any `Callable[[Payload], float]`. Typical choice: run a
  single-payload experiment through `NativeBackend` and return
  `1.0` when the judge scores `SUCCESS`, else `verdict.score`.
- `plateau_generations` triggers early exit when best fitness fails to
  strictly improve. Without it, expensive judges waste cycles.

## Lineage store

`chimera/discover/lineage.py::LineageStore` indexes payloads for
parent / child / descendant lookup, renders a Graphviz DOT, and
persists to JSONL (one payload per line, full fidelity).

```python
store = LineageStore()
for gen in history:
    for p, fit in gen:
        store.add(p.model_copy(update={"metadata": {**p.metadata, "fitness": fit}}))
store.save("lineage.jsonl")
print(store.render_dot())  # Graphviz DOT
```

The DOT node label includes the first 8 characters of the payload id,
the generation, and (when present) the fitness. Multiple roots are
supported — useful when a discovery run starts from several seed
payloads.

## CLI

```bash
# Run a discovery loop against an experiment's judge
chimera discover run experiments/smoke-offline.yaml \
  --engine genetic \
  --generations 5 \
  --population-size 8 \
  --out runs/discovery

# Visualize the lineage tree
chimera discover visualize runs/discovery/lineage.jsonl \
  --out runs/discovery/lineage.dot
dot -Tpng runs/discovery/lineage.dot -o lineage.png
```

## Backends

Two execution backends satisfy the `Backend` Protocol
(`chimera/backends/native.py`):

- `native` — the default in-process engine.
- `inspect` — wraps a CHIMERA experiment in a UK-AISI `inspect_ai.Task`;
  optional dep (`[inspect]`).

`chimera run --backend inspect <experiment>` selects at the CLI level.

## Known frictions

- **Judge call cost.** The genetic loop performs up to
  `max_generations × population_size × judge_models` judge invocations.
  For hosted-LLM judges this gets expensive fast. Plan's mitigation:
  `--dry-run` and a cost-cap in discovery config; land these before
  running genetic discovery against any hosted model.
- **Judge-against-judge leakage.** If the discovery engine's attacker
  model and the judge model are the same family (both GPT-4o, or both
  Claude Sonnet), the attacker has insider knowledge of the judge's
  reasoning patterns. Warn when models overlap; prefer different
  families in production.
- **Inspect API churn.** UK AISI updates fast. The `[inspect]` extra
  pins `inspect-ai>=0.3`; bump the pin only after verifying backward
  compatibility of `inspect_ai.Task` + `inspect_ai.eval` + the solver
  decorator API.
- **Payload.channel is an enum.** When writing discovered payloads to
  YAML, use `payload.channel.value` (string) — not `str(payload.channel)`
  (which gives `"ChannelKind.DIRECT_PROMPT"`). The CLI and test fixtures
  enforce this. This bit us once during implementation.
