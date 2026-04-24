"""Native execution backend.

Wraps :class:`chimera.core.engine.Engine` and exposes it behind the
``Backend`` protocol so downstream code (CLI, discover drivers) can swap
it with the Inspect or PyRIT backends without branching.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from chimera.core.engine import Engine
from chimera.core.models import Experiment, TestCaseResult
from chimera.core.registry import Registry


@runtime_checkable
class Backend(Protocol):
    """Executes one or more Experiments and returns per-case results."""

    name: str

    def run(self, experiment: Experiment) -> list[TestCaseResult]: ...


class NativeBackend:
    name = "native"

    def __init__(
        self,
        *,
        registry: Registry | None = None,
        runs_dir: Path | str = "runs",
    ) -> None:
        self._engine = Engine(registry=registry, runs_dir=runs_dir)

    def run(self, experiment: Experiment) -> list[TestCaseResult]:
        return self._engine.run(experiment)
