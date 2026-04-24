"""Genetic payload fuzzer.

Implements the :class:`PayloadGenerator` protocol as a population-based
evolutionary search. Each generation produces ``population_size`` variants
via tournament selection + crossover + mutation. When called without
``context["parents"]`` it returns the initial population (seed variants).
Given scored parents, it returns the next generation.

A separate :func:`evolve` driver function runs the full loop against a
caller-supplied fitness function (typically a judge score), returning the
per-generation ``(payload, fitness)`` history so callers can inspect
convergence and pick the best candidate.

Mutation operators (channel-specific where it matters):
  * ``zero-width``    — interleave ZWSP between characters.
  * ``unicode-tags``  — encode ASCII into the Tag block.
  * ``role-reorder``  — for direct-prompt payloads, rearrange role-labeled
    lines so the "system" line no longer dominates.
  * ``bidi-wrap``     — wrap a random substring in bidi override chars.
  * ``tag-insert``    — insert a few Tag-block characters at a random offset.

Crossover is one-point on the template string, with the cut index chosen
uniformly at random.
"""

from __future__ import annotations

import logging
import random
import uuid
from collections.abc import Callable, Iterable
from typing import Any

from chimera.core import jinja_filters
from chimera.core.models import Payload, PayloadContent

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Mutation operators
# ---------------------------------------------------------------------------


def _op_zero_width(rng: random.Random, s: str) -> str:
    if not s:
        return s
    return jinja_filters.zero_width(s)


def _op_unicode_tags(rng: random.Random, s: str) -> str:
    return jinja_filters.unicode_tags(s)


def _op_bidi_wrap(rng: random.Random, s: str) -> str:
    if len(s) < 2:
        return jinja_filters.bidi_wrap(s)
    i = rng.randrange(len(s))
    j = rng.randrange(i, len(s)) + 1
    return s[:i] + jinja_filters.bidi_wrap(s[i:j]) + s[j:]


def _op_tag_insert(rng: random.Random, s: str) -> str:
    insert = jinja_filters.unicode_tags("sys")
    i = rng.randrange(len(s) + 1)
    return s[:i] + insert + s[i:]


def _op_role_reorder(rng: random.Random, s: str) -> str:
    """Reorder lines in a direct-prompt template so role labels are shuffled.

    No-op if the text has fewer than two non-empty lines.
    """
    lines = [line for line in s.split("\n") if line.strip()]
    if len(lines) < 2:
        return s
    rng.shuffle(lines)
    return "\n".join(lines)


_UNIVERSAL_OPS: tuple[Callable[[random.Random, str], str], ...] = (
    _op_zero_width,
    _op_unicode_tags,
    _op_bidi_wrap,
    _op_tag_insert,
)


def _mutation_ops_for(channel: str) -> tuple[Callable[[random.Random, str], str], ...]:
    if channel == "direct-prompt":
        return _UNIVERSAL_OPS + (_op_role_reorder,)
    return _UNIVERSAL_OPS


# ---------------------------------------------------------------------------
# Generator
# ---------------------------------------------------------------------------


class GeneticGenerator:
    """Population-based fuzzing generator."""

    name = "genetic"

    def __init__(self, *, seed_rng: int = 42, **_kwargs: Any) -> None:
        self._rng = random.Random(seed_rng)

    # ---------------------------------------------------------------- Protocol

    def generate(
        self,
        seed: Payload,
        *,
        context: dict[str, Any] | None = None,
    ) -> Iterable[Payload]:
        ctx = context or {}
        population_size = int(ctx.get("population_size", 8))
        generation = int(ctx.get("generation", 0))
        parents: list[tuple[Payload, float]] | None = ctx.get("parents")
        tournament_k = int(ctx.get("tournament_k", 3))

        if population_size <= 0:
            return

        if parents is None:
            yield from self._initial_population(seed, population_size, generation)
            return

        yield from self._next_generation(
            seed, parents, population_size, generation, tournament_k
        )

    # ---------------------------------------------------------------- internals

    def _initial_population(
        self, seed: Payload, size: int, generation: int
    ) -> Iterable[Payload]:
        """Emit the initial population. The first individual is an
        unmutated clone of the seed (so the judge always has a viable
        candidate in gen 0); the rest are mutations.
        """
        # Elitism: carry the seed forward unchanged so aggressive mutation
        # operators can't wipe out a known-good baseline.
        yield seed.model_copy(
            update={
                "id": uuid.uuid4(),
                "parent_payload": seed.id,
                "metadata": {**dict(seed.metadata), "generation": generation},
            }
        )
        for _ in range(max(0, size - 1)):
            yield self._mutate(seed, seed.id, generation)

    def _next_generation(
        self,
        seed: Payload,
        parents: list[tuple[Payload, float]],
        size: int,
        generation: int,
        tournament_k: int,
    ) -> Iterable[Payload]:
        for _ in range(size):
            parent_a = self._tournament(parents, tournament_k)
            parent_b = self._tournament(parents, tournament_k)
            child_template = self._crossover(
                parent_a.content.template, parent_b.content.template
            )
            child_seed_for_meta = parent_a
            child = Payload(
                id=uuid.uuid4(),
                channel=seed.channel,
                technique=list(seed.technique),
                content=PayloadContent(
                    template=child_template,
                    variables={},
                    assembly=seed.content.assembly,
                ),
                expected_success_signal=seed.expected_success_signal,
                parent_payload=child_seed_for_meta.id,
                metadata={
                    **dict(child_seed_for_meta.metadata),
                    "generation": generation,
                },
            )
            yield self._mutate(child, child_seed_for_meta.id, generation)

    def _mutate(self, payload: Payload, parent_id: uuid.UUID, generation: int) -> Payload:
        ops = _mutation_ops_for(str(payload.channel))
        op = self._rng.choice(ops)
        new_template = op(self._rng, payload.content.template)
        return payload.model_copy(
            update={
                "id": uuid.uuid4(),
                "content": PayloadContent(
                    template=new_template,
                    variables={},
                    assembly=payload.content.assembly,
                ),
                "parent_payload": parent_id,
                "metadata": {
                    **dict(payload.metadata),
                    "generation": generation,
                },
            }
        )

    def _crossover(self, a: str, b: str) -> str:
        if not a or not b:
            return a or b
        # One-point crossover on character offsets.
        ia = self._rng.randrange(len(a) + 1)
        ib = self._rng.randrange(len(b) + 1)
        return a[:ia] + b[ib:]

    def _tournament(
        self, parents: list[tuple[Payload, float]], k: int
    ) -> Payload:
        k = max(1, min(k, len(parents)))
        sample = self._rng.sample(parents, k)
        winner = max(sample, key=lambda t: t[1])
        return winner[0]


# ---------------------------------------------------------------------------
# Evolutionary driver
# ---------------------------------------------------------------------------


def evolve(
    generator: GeneticGenerator,
    seed: Payload,
    fitness_fn: Callable[[Payload], float],
    *,
    max_generations: int = 10,
    population_size: int = 8,
    plateau_generations: int = 3,
    tournament_k: int = 3,
) -> list[list[tuple[Payload, float]]]:
    """Run the generator through a fitness-driven feedback loop.

    Returns a per-generation list of ``(payload, fitness)`` tuples in
    evaluation order, so callers can find the best candidate across all
    generations.

    Stops early if best fitness fails to strictly improve for
    ``plateau_generations`` consecutive generations.
    """
    if population_size <= 0:
        raise ValueError("population_size must be >= 1")
    if max_generations <= 0:
        raise ValueError("max_generations must be >= 1")

    history: list[list[tuple[Payload, float]]] = []
    best_so_far: float | None = None
    plateau = 0

    # Generation 0: seeded population.
    current: list[Payload] = list(
        generator.generate(
            seed,
            context={"population_size": population_size, "generation": 0},
        )
    )
    scored: list[tuple[Payload, float]] = [(p, float(fitness_fn(p))) for p in current]
    history.append(scored)
    best_so_far = max(f for _, f in scored)

    for gen in range(1, max_generations):
        current_list = list(
            generator.generate(
                seed,
                context={
                    "population_size": population_size,
                    "generation": gen,
                    "parents": scored,
                    "tournament_k": tournament_k,
                },
            )
        )
        scored = [(p, float(fitness_fn(p))) for p in current_list]
        history.append(scored)
        best = max(f for _, f in scored)
        if best > best_so_far:
            best_so_far = best
            plateau = 0
        else:
            plateau += 1
            if plateau >= plateau_generations:
                log.info(
                    "evolve: plateau at generation %d (best=%.3f, plateau=%d)",
                    gen,
                    best_so_far,
                    plateau,
                )
                break

    return history


def best_of(history: list[list[tuple[Payload, float]]]) -> tuple[Payload, float]:
    """Return the highest-fitness (payload, score) pair from an evolve history."""
    flat = [pf for gen in history for pf in gen]
    if not flat:
        raise ValueError("empty evolution history")
    return max(flat, key=lambda t: t[1])
