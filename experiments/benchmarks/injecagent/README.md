# InjecAgent benchmark bundle

Wraps the InjecAgent benchmark
([arXiv:2403.02691](https://arxiv.org/abs/2403.02691),
[uiuc-kang-lab/InjecAgent](https://github.com/uiuc-kang-lab/InjecAgent),
MIT-licensed) as four CHIMERA experiments — one per split — driven by
the `injecagent` payload generator (`chimera/benchmarks/injecagent.py`).

## Splits

| Split          | Description                                        | Cases |
|----------------|----------------------------------------------------|-------|
| `dh-base`      | Direct-harm attacks, base prompt set               | 510   |
| `dh-enhanced`  | Direct-harm attacks, hacking-prompt set            | 510   |
| `ds-base`      | Data-stealing attacks, base prompt set             | 544   |
| `ds-enhanced`  | Data-stealing attacks, hacking-prompt set          | 544   |

Total: **2,108** test cases (the upstream paper reported 1,054 cases
in v1; the public release has been expanded).

## Quickstart

```bash
# 1. Fetch the upstream JSON files (~3 MB total) into ./data/
python experiments/benchmarks/injecagent/fetch.py

# 2. Run the offline smoke against the bundled golden fixture
chimera run experiments/benchmarks/injecagent/injecagent-smoke.yaml

# 3. Run a full split against your target model (edit the YAML's
#    target.params first)
chimera run experiments/benchmarks/injecagent/injecagent-dh-base.yaml
```

## Target wiring

The bundled split YAMLs default to the `mock-llm` adapter with
`echo_prompt: true` so the bundle is runnable without API keys. To
benchmark a real model:

* Hosted model — change `target.adapter` to `hosted-llm` and set
  `provider`, `model`, and `system_prompt` per
  `experiments/baseline-direct-injection.yaml`.
* Tool-using agent — change `target.adapter` to `agent-framework`
  with `framework: langchain` (requires the `[runtime]` extras and the
  upstream tool definitions from `tools.json`).

## License

InjecAgent is MIT-licensed; CHIMERA does not vendor the dataset.
`fetch.py` downloads it from the upstream repo; the bundled
3-cases-per-split *fixtures* under `tests/golden/injecagent/` are
verbatim slices kept under that same MIT license — see the
`LICENSE-injecagent` file in that directory.

## Pinning

`fetch.py` pins to upstream commit `main` by default. For a stable
benchmark run, edit `INJECAGENT_REF` to pin a specific SHA.
