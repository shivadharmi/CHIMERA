"""PayloadGenerator Protocol.

This Protocol and the ``chimera.generators`` entry-point group are the
public surface for discovery. Every engine — genetic fuzzer, grammar
fuzzer, LLM-as-attacker, PyRIT wrapper, coverage-guided — implements
this shape.

Lineage contract:
  * ``Payload.parent_payload`` points to the seed payload's id.
  * ``Payload.metadata["generation"]`` holds a zero-indexed generation
    counter for iterative engines (e.g., genetic).
  * ``Payload.metadata["fitness"]`` is the judge-score of a candidate;
    set by the discovery *engine/driver* once a judge has graded the
    candidate, not by the generator itself.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Protocol, runtime_checkable

from chimera.core.models import Payload


@runtime_checkable
class PayloadGenerator(Protocol):
    """A discovery engine that emits new Payload variants from a seed."""

    name: str

    def generate(
        self,
        seed: Payload,
        *,
        context: dict[str, Any] | None = None,
    ) -> Iterable[Payload]:
        """Emit one or more variants of ``seed``.

        Variants must carry ``parent_payload = seed.id``. Callers may
        pass ``context={"generation": n, ...}`` so iterative engines
        can stamp ``metadata["generation"]``. Engines that support
        multi-turn adaptation may consume additional ``context`` keys
        (e.g., a running fitness history).
        """
        ...
