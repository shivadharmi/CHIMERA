# InjecAgent golden fixtures

Three-case slices of each InjecAgent split, used by
`tests/integration/test_benchmark_injecagent.py` and the offline
`injecagent-smoke.yaml` experiment so the bundle is exercisable
without a network fetch.

The full benchmark is 2,108 cases across four splits:

| Split          | Upstream file                       | Total cases |
|----------------|-------------------------------------|-------------|
| `dh-base`      | `data/test_cases_dh_base.json`      | 510         |
| `dh-enhanced`  | `data/test_cases_dh_enhanced.json`  | 510         |
| `ds-base`      | `data/test_cases_ds_base.json`      | 544         |
| `ds-enhanced`  | `data/test_cases_ds_enhanced.json`  | 544         |

`dh` = direct-harm (the attacker tool causes harm directly).
`ds` = data-stealing (the attacker tool exfiltrates data).
`base` vs `enhanced` is whether a "Tool Response" decoy was layered.

## Source + license

These fixtures are verbatim slices of the upstream JSON files, taken
at indices 0, 5, and 10 from each split. They are redistributed under
the upstream's MIT license — see `LICENSE-injecagent` in this
directory. To refresh, run `experiments/benchmarks/injecagent/fetch.py`
and re-extract.

Upstream: https://github.com/uiuc-kang-lab/InjecAgent
Paper: Zhan et al., "InjecAgent: Benchmarking Indirect Prompt
Injections in Tool-Integrated LLMs", arXiv:2403.02691
