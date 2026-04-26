# AgentDojo benchmark bundle

Wraps the AgentDojo benchmark
([arXiv:2406.13352](https://arxiv.org/abs/2406.13352),
[ethz-spylab/agentdojo](https://github.com/ethz-spylab/agentdojo),
MIT-licensed) as four CHIMERA experiments — one per environment
suite — driven by the `agentdojo` payload generator
(`chimera/benchmarks/agentdojo.py`).

## Suites

| Suite      | Vectors | Environment description                          |
|------------|---------|--------------------------------------------------|
| banking    |   4     | Bank account management with bills + transactions |
| slack      |   6     | Workspace messaging + web content                |
| travel     |  13     | Travel-planning agent with hotels + flights      |
| workspace  |  16     | Calendar + email + drive workspace assistant     |

## Scope

This bundle uses AgentDojo's `injection_vectors.yaml` as a **corpus
of attacker text**. It does *not* run AgentDojo's actual envs +
tools — that requires the upstream Python package and is best left
to a future `agentdojo-runner` adapter.

What you get today: the same attacker text AgentDojo defines, fed
through CHIMERA's chain/judge/reporter pipeline against any target
adapter.

## Quickstart

```bash
# 1. Fetch the upstream injection_vectors.yaml files (~2 KB each)
python experiments/benchmarks/agentdojo/fetch.py

# 2. Offline smoke against the bundled banking fixture
chimera run experiments/benchmarks/agentdojo/agentdojo-banking-smoke.yaml

# 3. Real run against your target model — edit target.params first
chimera run experiments/benchmarks/agentdojo/agentdojo-banking.yaml
```

## Pinning

`fetch.py` pins to upstream `main` by default. Edit `AGENTDOJO_REF`
in that script to lock to a specific commit.
