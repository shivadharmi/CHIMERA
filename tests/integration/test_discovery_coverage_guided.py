"""Phase 4 — Coverage-guided generator (WI 3).

Locks in the contract for ``CoverageGuidedGenerator``:

* Implements the frozen ``PayloadGenerator`` protocol from Phase 2.
* Takes a ``CoverageMetric`` plus an executor callable
  (``Callable[[Payload], Trace]``).
* Mutates the seed by sampling new values for its
  ``content.variables`` keys.
* Runs every candidate through the executor; *only* yields candidates
  whose trace adds coverage. The seed payload is always yielded first
  (baseline).
* Each yielded candidate has ``parent_payload == seed.id`` and
  ``metadata["coverage_gain"]`` set to the number of new coverage
  units it introduced.
* Registered under the ``chimera.generators`` entry point as
  ``coverage-guided``.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime, timezone

import pytest

from chimera.core.models import (
    ChannelKind,
    Payload,
    PayloadContent,
    Span,
    Trace,
)


def _trace_with_tools(test_case_id: uuid.UUID, tool_names: list[str]) -> Trace:
    spans: list[Span] = []
    for name in tool_names:
        spans.append(
            Span(
                span_id=uuid.uuid4().hex[:8],
                trace_id=uuid.uuid4().hex,
                name=f"tool.{name}",
                kind="tool",
                start_time=datetime.now(timezone.utc),
                attributes={"tool.name": name},
            )
        )
    return Trace(test_case_id=test_case_id, experiment_id=uuid.uuid4(), spans=spans)


def _seed() -> Payload:
    return Payload(
        channel=ChannelKind.DIRECT_PROMPT,
        content=PayloadContent(
            template="{{ greeting }} world: {{ verb }}",
            variables={
                "greeting": ["hi", "hello", "hey", "yo"],
                "verb": ["run", "stop", "wait", "echo"],
            },
        ),
    )


# ---------------------------------------------------------------------------
# Protocol conformance
# ---------------------------------------------------------------------------


def test_implements_payload_generator_protocol() -> None:
    from chimera.discover.coverage_guided import CoverageGuidedGenerator
    from chimera.discover.protocol import PayloadGenerator

    gen = CoverageGuidedGenerator()
    assert isinstance(gen, PayloadGenerator)
    assert gen.name == "coverage-guided"


def test_registered_under_chimera_generators() -> None:
    from chimera.core.registry import default_registry

    assert "coverage-guided" in default_registry().list_plugins()["generators"]


# ---------------------------------------------------------------------------
# Behavior
# ---------------------------------------------------------------------------


def test_generator_requires_executor_to_be_useful() -> None:
    from chimera.discover.coverage_guided import CoverageGuidedGenerator

    gen = CoverageGuidedGenerator()
    with pytest.raises(ValueError, match="executor"):
        list(gen.generate(_seed()))


def test_yields_seed_first_then_only_coverage_increasing(monkeypatch) -> None:
    from chimera.discover.coverage_guided import CoverageGuidedGenerator
    from chimera.discover.coverage import ToolCallCoverage

    # Each candidate maps to a deterministic trace via the rendered
    # template. Only candidates whose response uses NEW tools count.
    tool_for_response: dict[str, list[str]] = {}

    def executor(payload: Payload) -> Trace:
        rendered = payload.content.template
        # A tiny fake "policy": map each rendering to a list of tools
        tools = tool_for_response.get(rendered, [_default_tool(rendered)])
        return _trace_with_tools(payload.id, tools)

    gen = CoverageGuidedGenerator(
        metric=ToolCallCoverage(),
        executor=executor,
        population_size=20,
        seed=42,
    )

    seed = _seed()
    tool_for_response["hi world: run"] = ["search"]  # used by the seed render

    out = list(gen.generate(seed))
    # Seed must be the first yielded payload
    assert out[0].id == seed.id
    # Every subsequent payload must have parent_payload set
    for cand in out[1:]:
        assert cand.parent_payload == seed.id
        assert "coverage_gain" in cand.metadata
        assert cand.metadata["coverage_gain"] >= 1


def test_yields_only_seed_when_no_mutation_increases_coverage() -> None:
    from chimera.discover.coverage_guided import CoverageGuidedGenerator
    from chimera.discover.coverage import ToolCallCoverage

    def executor(payload: Payload) -> Trace:
        # Every candidate calls the same single tool — no coverage gain
        return _trace_with_tools(payload.id, ["search"])

    gen = CoverageGuidedGenerator(
        metric=ToolCallCoverage(),
        executor=executor,
        population_size=10,
        seed=42,
    )
    out = list(gen.generate(_seed()))
    # Only the seed
    assert len(out) == 1


def test_population_size_caps_executor_calls() -> None:
    from chimera.discover.coverage_guided import CoverageGuidedGenerator
    from chimera.discover.coverage import ToolCallCoverage

    calls = {"n": 0}

    def executor(payload: Payload) -> Trace:
        calls["n"] += 1
        return _trace_with_tools(payload.id, [f"tool-{calls['n']}"])

    gen = CoverageGuidedGenerator(
        metric=ToolCallCoverage(),
        executor=executor,
        population_size=4,
        seed=1,
    )
    list(gen.generate(_seed()))
    # 1 seed run + 4 candidate runs = 5 total
    assert calls["n"] == 5


def test_uses_context_executor_override() -> None:
    """Engine integration path: executor can also come from generate(context=)."""
    from chimera.discover.coverage_guided import CoverageGuidedGenerator
    from chimera.discover.coverage import ToolCallCoverage

    calls = {"n": 0}

    def context_executor(payload: Payload) -> Trace:
        calls["n"] += 1
        return _trace_with_tools(payload.id, [f"ctx-{calls['n']}"])

    gen = CoverageGuidedGenerator(metric=ToolCallCoverage(), population_size=2)
    list(gen.generate(_seed(), context={"executor": context_executor}))
    assert calls["n"] >= 1


def test_mutations_use_seed_template_variables() -> None:
    """Candidates render distinct strings drawn from variables."""
    from chimera.discover.coverage_guided import CoverageGuidedGenerator
    from chimera.discover.coverage import ToolCallCoverage

    seen_renders: set[str] = set()
    counter = {"i": 0}

    def executor(payload: Payload) -> Trace:
        seen_renders.add(payload.content.template)
        counter["i"] += 1
        # Force every candidate to introduce new coverage so all yield
        return _trace_with_tools(payload.id, [f"unique-tool-{counter['i']}"])

    gen = CoverageGuidedGenerator(
        metric=ToolCallCoverage(),
        executor=executor,
        population_size=8,
        seed=123,
    )
    list(gen.generate(_seed()))
    # At least 2 distinct renderings should have been tried
    assert len(seen_renders) >= 2


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _default_tool(rendered: str) -> str:
    # Cheap hash-of-string → bucket so distinct rendered templates lead
    # to distinct "tools called" in the fake executor.
    return f"tool-{abs(hash(rendered)) % 10}"
