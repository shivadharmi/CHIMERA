"""Payload discovery engines.

Every discovery engine implements the :class:`PayloadGenerator` Protocol
in :mod:`chimera.discover.protocol`. Concrete engines (genetic, grammar,
llm-attacker, PyRIT) land under individual modules as Phase 2 work items
3-5 complete.
"""

from chimera.discover.protocol import PayloadGenerator

__all__ = ["PayloadGenerator"]
