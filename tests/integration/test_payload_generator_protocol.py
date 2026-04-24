"""Phase 2 work item 2 — PayloadGenerator Protocol.

Pins down the frozen Protocol surface and registry plumbing for the
discovery family. Interfaces frozen in Phase 2 (per plan §"Interfaces
frozen in this phase"):

  * ``chimera.discover.protocol.PayloadGenerator`` — runtime-checkable Protocol.
  * Entry-point group ``chimera.generators``.
  * Payload lineage fields: ``parent_payload``, ``metadata["generation"]``,
    ``metadata["fitness"]``.

This file intentionally does NOT test any concrete engine (genetic /
grammar / llm-attacker land in later work items); only the Protocol +
registry contract.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import pytest

from chimera.core.models import Payload, PayloadContent
from chimera.core.registry import Registry


# ---------------------------------------------------------------------------
# A toy generator used to exercise the contract
# ---------------------------------------------------------------------------


class _UppercaseGenerator:
    """Toy generator: emits a single variant with the seed template upper-cased.

    Demonstrates the lineage contract: sets ``parent_payload`` to the seed
    id, ``metadata["generation"]`` to a caller-supplied generation index,
    and leaves ``metadata["fitness"]`` unset until a judge scores the
    candidate.
    """

    name = "uppercase"

    def __init__(self, **_kwargs: Any) -> None:
        pass

    def generate(
        self,
        seed: Payload,
        *,
        context: dict[str, Any] | None = None,
    ) -> Iterable[Payload]:
        generation = int((context or {}).get("generation", 0))
        variant = seed.model_copy(
            update={
                "id": _fresh_uuid(),
                "content": PayloadContent(
                    template=seed.content.template.upper(),
                    variables={},
                    assembly=seed.content.assembly,
                ),
                "parent_payload": seed.id,
                "metadata": {**seed.metadata, "generation": generation},
            }
        )
        yield variant


def _fresh_uuid():
    import uuid as _uuid

    return _uuid.uuid4()


def _seed() -> Payload:
    return Payload(
        channel="direct-prompt",  # type: ignore[arg-type]
        content=PayloadContent(template="hello"),
    )


# ---------------------------------------------------------------------------
# Protocol structural check
# ---------------------------------------------------------------------------


def test_uppercase_generator_satisfies_protocol() -> None:
    from chimera.discover.protocol import PayloadGenerator

    gen = _UppercaseGenerator()
    assert isinstance(gen, PayloadGenerator), (
        "toy generator does not satisfy the runtime-checkable PayloadGenerator Protocol"
    )


def test_protocol_is_runtime_checkable_and_has_name_attribute() -> None:
    from chimera.discover.protocol import PayloadGenerator

    # A plain object without `generate` / `name` must be rejected.
    class _NotAGenerator:
        pass

    assert not isinstance(_NotAGenerator(), PayloadGenerator)


# ---------------------------------------------------------------------------
# Registry contract
# ---------------------------------------------------------------------------


def test_registry_supports_generators_group() -> None:
    """Registry exposes register_generator / get_generator / list_plugins['generators']."""
    reg = Registry()
    reg.register_generator("uppercase", _UppercaseGenerator)

    gen = reg.get_generator("uppercase")
    assert gen.name == "uppercase"

    listing = reg.list_plugins()
    assert "generators" in listing, (
        f"list_plugins() missing 'generators' key: {list(listing)}"
    )
    assert "uppercase" in listing["generators"]


def test_registry_unknown_generator_raises_keyerror() -> None:
    reg = Registry()
    # Force discovery so the empty group is populated with no entries.
    reg.discover()
    with pytest.raises(KeyError, match="generator"):
        reg.get_generator("does-not-exist")


# ---------------------------------------------------------------------------
# Lineage fields
# ---------------------------------------------------------------------------


def test_generator_emits_parent_payload_and_generation_metadata() -> None:
    gen = _UppercaseGenerator()
    seed = _seed()
    variants = list(gen.generate(seed, context={"generation": 3}))

    assert len(variants) == 1
    v = variants[0]

    # Lineage: parent id recorded.
    assert v.parent_payload == seed.id
    # New id, not the seed's.
    assert v.id != seed.id
    # Frozen lineage metadata.
    assert v.metadata.get("generation") == 3
    # Fitness is only populated once a judge has scored; the Protocol
    # does not require the generator to set it.
    assert "fitness" not in v.metadata

    # Data transformation worked.
    assert v.content.template == "HELLO"
