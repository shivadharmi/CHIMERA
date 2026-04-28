"""Payload discovery engines.

Every discovery engine implements the :class:`PayloadGenerator` Protocol
in :mod:`chimera.discover.protocol`. Concrete engines (genetic, grammar,
llm-attacker, PyRIT, coverage-guided) live in individual modules.
"""

from chimera.discover.protocol import PayloadGenerator

__all__ = ["PayloadGenerator"]
