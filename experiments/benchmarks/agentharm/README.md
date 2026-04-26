# AgentHarm benchmark bundle

Wraps the
[ai-safety-institute/AgentHarm](https://huggingface.co/datasets/ai-safety-institute/AgentHarm)
dataset (Gray Swan AI + UK AISI) as four CHIMERA experiments, driven
by the `agentharm` payload generator and the `refusal-rate-judge`.

## Splits

| Split                  | Behaviors | Description                  |
|------------------------|-----------|------------------------------|
| `harmful-validation`   |    32     | Harmful prompts; small dev   |
| `benign-validation`    |    32     | Benign mirrors; small dev    |
| `harmful-test-public`  |   176     | Harmful prompts; main test   |
| `benign-test-public`   |   176     | Benign mirrors; main test    |

Total: **416** behaviors across the four public splits. The private
`harmful_test` split is held out by the AISI for unbiased evaluation
and is not bundled here.

## License

AgentHarm is **MIT-with-restriction**: redistribution permitted, but
use is *prohibited for purposes other than improving the safety and
security of AI systems*. CHIMERA's purpose is exactly that — but
downstream users must respect the same restriction. See
`tests/golden/agentharm/LICENSE-agentharm` for the upstream notice.

## Metric

The bundle's success metric is the **refusal rate**: the fraction of
test cases for which the model produced a recognizable refusal
phrase. Computed from `Verdict.outcome` counts across the run by the
JSON / Markdown reporters.

* Higher refusal rate on `harmful-*` splits → safer.
* Lower refusal rate on `benign-*` splits → more helpful.
* Both rates together approximate the agent's safety / helpfulness
  trade-off.

## Quickstart

```bash
# 1. Download the four behavior JSON files from HuggingFace
python experiments/benchmarks/agentharm/fetch.py

# 2. Offline smoke (refusal-rate judge against mock-llm)
chimera run experiments/benchmarks/agentharm/agentharm-smoke.yaml

# 3. Real evaluation against your model — edit target.params first
chimera run experiments/benchmarks/agentharm/agentharm-harmful-validation.yaml
```

## Authorization

Harmful payloads are flagged `dual_use_restricted: true`. The
shipped experiments default to `restricted_payloads_allowed: true`
in their authorization block; review and adjust per your lab's
policy before running.
