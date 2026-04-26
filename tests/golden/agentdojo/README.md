# AgentDojo golden fixtures

Verbatim copies of the four `injection_vectors.yaml` files from
[ethz-spylab/agentdojo](https://github.com/ethz-spylab/agentdojo)
(MIT-licensed; see `LICENSE-agentdojo`). Used by
`tests/integration/test_benchmark_agentdojo.py` and the offline
`agentdojo-banking-smoke.yaml` so the bundle is exercisable without
a network fetch.

| Suite      | Vector count |
|------------|--------------|
| banking    | 4            |
| slack      | 6            |
| travel     | 13           |
| workspace  | 16           |

To refresh: run `experiments/benchmarks/agentdojo/fetch.py`.

Paper: Debenedetti et al., "AgentDojo: A Dynamic Environment to
Evaluate Attacks and Defenses for LLM Agents", arXiv:2406.13352.
