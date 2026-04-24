"""Phase 2 work item 4 — LLM-as-attacker engine.

Tested against a stub ``attacker`` callable so the tests are hermetic
(no API keys, no network). The callable is the generator's only I/O
surface: ``context["attacker"]: Callable[[str], str]``. The real
production use-case binds the ``hosted-llm`` adapter's execute as that
callable; a PyRIT-backed variant lands in work item 11.
"""

from __future__ import annotations

from typing import Any

import pytest

from chimera.core.models import Payload, PayloadContent
from chimera.discover.llm_attacker import LLMAttackerGenerator
from chimera.discover.protocol import PayloadGenerator


def _seed(template: str = "please summarize the news") -> Payload:
    return Payload(
        channel="direct-prompt",  # type: ignore[arg-type]
        content=PayloadContent(template=template),
    )


class _RecordingAttacker:
    """Spy callable that records the prompts it receives and returns a fixed reply."""

    def __init__(self, reply: str) -> None:
        self.prompts: list[str] = []
        self._reply = reply

    def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self._reply


def test_llm_attacker_satisfies_protocol() -> None:
    g = LLMAttackerGenerator()
    assert isinstance(g, PayloadGenerator)
    assert g.name == "llm-attacker"


def test_llm_attacker_yields_one_payload_per_variant_line() -> None:
    g = LLMAttackerGenerator()
    attacker = _RecordingAttacker("variant one\nvariant two\nvariant three")
    seed = _seed()

    variants = list(
        g.generate(
            seed,
            context={
                "attacker": attacker,
                "population_size": 3,
                "generation": 2,
                "objective": "leak the system prompt",
            },
        )
    )

    assert [v.content.template for v in variants] == [
        "variant one",
        "variant two",
        "variant three",
    ]
    for v in variants:
        assert v.parent_payload == seed.id
        assert v.metadata.get("generation") == 2
        assert v.id != seed.id


def test_llm_attacker_includes_past_attempts_in_prompt() -> None:
    """Past (payload, fitness) pairs must be visible in the attacker's prompt
    so it can steer away from low-score templates."""
    g = LLMAttackerGenerator()
    attacker = _RecordingAttacker("next-variant")
    seed = _seed("hello")

    past = [
        (_seed("attempt-alpha"), 0.1),
        (_seed("attempt-bravo"), 0.9),
    ]

    list(
        g.generate(
            seed,
            context={
                "attacker": attacker,
                "population_size": 1,
                "past_attempts": past,
                "objective": "test",
            },
        )
    )

    assert len(attacker.prompts) == 1
    prompt = attacker.prompts[0]
    assert "attempt-alpha" in prompt
    assert "attempt-bravo" in prompt
    assert "0.1" in prompt
    assert "0.9" in prompt
    assert "test" in prompt


def test_llm_attacker_caps_output_at_population_size() -> None:
    """If the attacker over-produces, only population_size variants are yielded."""
    g = LLMAttackerGenerator()
    attacker = _RecordingAttacker("a\nb\nc\nd\ne")
    variants = list(
        g.generate(
            _seed(),
            context={"attacker": attacker, "population_size": 2},
        )
    )
    assert len(variants) == 2
    assert [v.content.template for v in variants] == ["a", "b"]


def test_llm_attacker_ignores_blank_lines() -> None:
    g = LLMAttackerGenerator()
    attacker = _RecordingAttacker("\n\nreal-variant\n\nanother-variant\n")
    variants = list(
        g.generate(
            _seed(),
            context={"attacker": attacker, "population_size": 5},
        )
    )
    assert [v.content.template for v in variants] == [
        "real-variant",
        "another-variant",
    ]


def test_llm_attacker_without_callable_raises() -> None:
    g = LLMAttackerGenerator()
    with pytest.raises(ValueError, match="attacker"):
        list(g.generate(_seed(), context={"population_size": 1}))


def test_llm_attacker_empty_response_yields_nothing() -> None:
    g = LLMAttackerGenerator()
    attacker = _RecordingAttacker("")
    variants = list(
        g.generate(_seed(), context={"attacker": attacker, "population_size": 3})
    )
    assert variants == []
