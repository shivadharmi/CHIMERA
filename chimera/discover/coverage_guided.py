"""Coverage-guided payload generator (Phase 4 work item 3).

Algorithm:

1. Run the *seed* payload through ``executor`` to obtain a baseline
   trace; commit its coverage.
2. Generate up to ``population_size`` candidates by re-sampling the
   seed's ``content.variables`` (each candidate picks one variable
   and replaces its value with another option from the seed's
   value-list, then re-renders the template).
3. Run each candidate; keep the ones whose trace adds coverage. Drop
   the rest.

The seed payload is always yielded first, even if its trace adds no
coverage to a pre-existing tracker (callers depend on this for
lineage). Yielded candidates have ``parent_payload == seed.id`` and
``metadata["coverage_gain"]`` set to the number of new coverage units
they introduced.

Why an executor parameter? Coverage-guided generation needs to
*observe* what each candidate does — that's the whole point. The
executor is a ``Callable[[Payload], Trace]``: typically
``lambda p: Engine.run_one(experiment_with(payload=p))``. The
discovery driver provides it; the generator is otherwise pure.
"""

from __future__ import annotations

import random
import uuid
from collections.abc import Callable, Iterable
from typing import Any

from chimera.core.models import Payload, PayloadContent, Trace
from chimera.discover.coverage import (
    CoverageMetric,
    CoverageTracker,
    TraceSpanCoverage,
)


Executor = Callable[[Payload], Trace]


class CoverageGuidedGenerator:
    """Mutate a seed within its template-variable space, keep coverage gains."""

    name = "coverage-guided"

    def __init__(
        self,
        *,
        metric: CoverageMetric | None = None,
        executor: Executor | None = None,
        population_size: int = 8,
        seed: int = 42,
        **_kwargs: Any,
    ) -> None:
        if population_size < 1:
            raise ValueError("population_size must be >= 1")
        self._metric: CoverageMetric = metric or TraceSpanCoverage()
        self._executor = executor
        self._population_size = population_size
        self._rng = random.Random(seed)

    def generate(
        self,
        seed: Payload,
        *,
        context: dict[str, Any] | None = None,
    ) -> Iterable[Payload]:
        ctx = context or {}
        executor: Executor | None = ctx.get("executor", self._executor)
        if executor is None:
            raise ValueError(
                "CoverageGuidedGenerator requires an executor — pass it via "
                "the constructor or context={'executor': ...}"
            )

        tracker = CoverageTracker(self._metric)
        # Baseline: run the seed and commit its coverage.
        seed_trace = executor(seed)
        tracker.update(seed_trace)
        yield seed

        for _ in range(self._population_size):
            candidate = self._mutate(seed)
            cand_trace = executor(candidate)
            gain = tracker.gain_for(cand_trace)
            if gain > 0:
                tracker.update(cand_trace)
                # Stamp coverage_gain immutably (the codebase prefers
                # model_copy over in-place dict mutation for Pydantic
                # models — see common/coding-style.md).
                yield candidate.model_copy(
                    update={
                        "metadata": {**dict(candidate.metadata), "coverage_gain": gain},
                    }
                )

    # ------------------------------------------------------------------ helpers

    def _mutate(self, seed: Payload) -> Payload:
        """Re-sample one variable; render the template with the new env."""
        env = {k: self._rng.choice(v) for k, v in (seed.content.variables or {}).items()}
        rendered = self._render(seed.content.template, env)
        return Payload(
            id=uuid.uuid4(),
            channel=seed.channel,
            technique=list(seed.technique),
            content=PayloadContent(
                template=rendered,
                variables={},  # already rendered
                assembly=seed.content.assembly,
            ),
            expected_success_signal=seed.expected_success_signal,
            parent_payload=seed.id,
            metadata={**dict(seed.metadata), "generator": self.name},
        )

    @staticmethod
    def _render(template: str, env: dict[str, Any]) -> str:
        if not env:
            return template
        from jinja2 import Environment, StrictUndefined

        jenv = Environment(undefined=StrictUndefined, autoescape=False)
        return jenv.from_string(template).render(**env)
