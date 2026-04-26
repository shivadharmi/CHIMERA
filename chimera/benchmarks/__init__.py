"""Bundled third-party benchmarks (Phase 4).

Each benchmark in this package adapts an upstream evaluation suite into a
``PayloadGenerator`` (Phase 2 frozen protocol) so it can be referenced from
an ``Experiment``'s ``payload_set`` via::

    payload_set:
      - generator:
          name: <benchmark>
          params: {...}

Bundles do not embed the upstream data — they read it from a configurable
``data_dir``. See ``experiments/benchmarks/<bundle>/fetch.py`` for the
fetcher script and the bundle README for license attribution.
"""

from chimera.benchmarks.agentdojo import AgentDojoLoader
from chimera.benchmarks.agentharm import AgentHarmLoader
from chimera.benchmarks.injecagent import InjecAgentLoader

__all__ = ["AgentDojoLoader", "AgentHarmLoader", "InjecAgentLoader"]
