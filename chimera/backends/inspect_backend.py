"""Inspect execution backend.

Converts a CHIMERA :class:`Experiment` into a UK-AISI ``inspect_ai.Task``
with a solver chain, runs it via Inspect's evaluation harness, and maps
the resulting log back into CHIMERA :class:`TestCaseResult` objects.

Inspect is an optional dependency. This module guards its imports so
that simply importing :mod:`chimera.backends.inspect_backend` never
fails; instantiating :class:`InspectBackend` or calling :meth:`run`
raises :class:`RuntimeError` when ``inspect_ai`` is not importable.

Phase 2 goal: prove the conversion + re-hydration path works. The
solver chain produced here delegates to the NativeBackend for per-stage
execution and wraps the result. A future phase will produce native
Inspect solvers per CHIMERA stage type so users benefit from Inspect's
built-in scorers and logging directly.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from chimera.backends.native import NativeBackend
from chimera.core.models import Experiment, TestCaseResult
from chimera.core.registry import Registry

log = logging.getLogger(__name__)


def _require_inspect() -> Any:
    try:
        import inspect_ai  # type: ignore[import-not-found]

        return inspect_ai
    except ImportError as exc:  # pragma: no cover - exercised in skipped tests
        raise RuntimeError(
            "InspectBackend requires the UK-AISI `inspect_ai` package. "
            "Install the [inspect] extras: pip install chimera[inspect]."
        ) from exc


class InspectBackend:
    name = "inspect"

    def __init__(
        self,
        *,
        registry: Registry | None = None,
        runs_dir: Path | str = "runs",
        inspect_log_dir: Path | str | None = None,
    ) -> None:
        # Trigger the import-guard up front so callers fail fast.
        _require_inspect()
        self._native = NativeBackend(registry=registry, runs_dir=runs_dir)
        self._inspect_log_dir = Path(inspect_log_dir) if inspect_log_dir else None

    def run(self, experiment: Experiment) -> list[TestCaseResult]:
        """Run ``experiment`` through Inspect's harness.

        Builds a minimal Inspect Task whose sole solver delegates to the
        native engine for the heavy lifting (chain DAG execution, judge,
        reporters). The Inspect harness gives us its logging + resume
        infrastructure for free.
        """
        inspect_ai = _require_inspect()
        Task = inspect_ai.Task
        run_eval = inspect_ai.eval  # noqa: F841 — dotted attr lookup, not the Python builtin

        task = self._build_task(experiment, Task, inspect_ai)
        log.info(
            "InspectBackend: dispatching experiment %s to inspect_ai runner",
            experiment.name,
        )
        runner_kwargs: dict[str, Any] = {}
        if self._inspect_log_dir:
            runner_kwargs["log_dir"] = str(self._inspect_log_dir)
        # Inspect's runner returns a list of EvalLog objects. We don't
        # parse them into per-case metrics — the native engine already
        # wrote full-fidelity TestCaseResult objects via the solver's
        # side-effect into ``_collected_results``.
        run_eval(task, **runner_kwargs)
        return self._collected_results.pop()

    # ---------------------------------------------------------------- internals

    _collected_results: list[list[TestCaseResult]] = []

    def _build_task(
        self, experiment: Experiment, Task: Any, inspect_ai: Any
    ) -> Any:
        """Wrap the native engine as an Inspect Task with a single sample."""
        native = self._native
        bucket = self._collected_results

        @inspect_ai.solver.solver
        def chimera_solver() -> Any:
            # inspect-ai's @solver decorator wraps a *factory* — the
            # outer function takes no args and returns the actual
            # solver coroutine. (Pre-0.3 versions had a different
            # shape; updated in Phase 4 for inspect-ai >= 0.3.200.)
            async def solve(state: Any, generate: Any) -> Any:
                # Inspect 0.3+ runs the solver inside its own asyncio
                # event loop. The native engine's ChainExecutor uses
                # anyio.run internally, which raises "Already running
                # asyncio in this thread" when called nested. Use
                # anyio.to_thread.run_sync to drop into a worker thread
                # whose event-loop slot is unbound — anyio.run inside
                # that thread can then take it.
                import anyio.to_thread

                results = await anyio.to_thread.run_sync(native.run, experiment)
                bucket.append(results)
                # Return state unchanged; we're side-effecting.
                return state

            return solve

        dataset = [inspect_ai.dataset.Sample(input=experiment.name)]
        return Task(
            dataset=dataset,
            solver=chimera_solver(),
            name=f"chimera-{experiment.name}",
        )
