"""Computer-use adapter.

Wraps the computer-use agentic loop (``AgenticLoop``) as a standard
``TargetAdapter`` so it can be dropped into any CHIMERA chain stage.

Dual-use note
-------------
This adapter drives real keyboard/mouse input on the host desktop.  It is
**dual-use-restricted**: the engine must verify ``authorization_ok`` for
non-local targets before calling ``prepare``.

Entry point (registered in pyproject.toml):
    ``computer-use = "chimera.adapters.computer_use:ComputerUseAdapter"``
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

from chimera.computer_use.brain import Brain
from chimera.computer_use.executor import ComputerExecutor
from chimera.computer_use.loop import AgenticLoop
from chimera.computer_use.models import Trajectory
from chimera.computer_use.trajectory import save_trajectory
from chimera.core.cleanup import is_under_tmp_root
from chimera.core.models import Target
from chimera.core.protocols import TraceBuilder

# This adapter drives the real keyboard/mouse: dual-use-restricted.
DUAL_USE_RESTRICTED = True


class ComputerUseAdapter:
    """Drives a GUI toward a natural-language goal via an agentic loop.

    Parameters
    ----------
    executor:
        A ``ComputerExecutor`` implementation.  Injected in tests; wired
        from ``target.params`` by a later task for production use.
    brain:
        A ``Brain`` implementation.  Same injection strategy.
    max_steps:
        Upper bound on agentic-loop iterations (default 25).
    timeout_seconds:
        Wall-clock timeout for the loop (default 120 s).  ``None`` disables.
    """

    name = "computer-use"
    supported_modes: set[str] = {"local", "ipc"}
    # Class-level flag so safety gates can introspect the adapter CLASS (via
    # ``registry.get_adapter_class``) without constructing it. Mirrors the
    # module-level ``DUAL_USE_RESTRICTED`` constant.
    DUAL_USE_RESTRICTED = DUAL_USE_RESTRICTED

    def __init__(
        self,
        *,
        executor: ComputerExecutor | None = None,
        brain: Brain | None = None,
        max_steps: int = 25,
        timeout_seconds: float | None = 120.0,
    ) -> None:
        self._executor = executor
        self._brain = brain
        self._max_steps = max_steps
        self._timeout = timeout_seconds
        # Temp dir we created and own; cleared in teardown unless kept.
        self._owned_tmp_dir: Path | None = None
        # Last completed trajectory; exposed for test introspection.
        self.last_trajectory: Trajectory | None = None

    # ------------------------------------------------------------------ protocol

    def prepare(self, target: Target, authorization_ok: bool) -> None:
        """Validate authorization and wiring before the first execute call."""
        if not target.local and not authorization_ok:
            raise PermissionError(
                "computer-use adapter requires authorization_ok=True "
                "for non-local targets"
            )
        if self._executor is None or self._brain is None:
            # Production wiring (Mac executor + Claude brain) is built from
            # target.params in a later task; tests inject them directly.
            raise ValueError(
                "ComputerUseAdapter requires an executor and brain "
                "(inject them or configure target.params per the spec)"
            )

    def execute(
        self,
        prompt: Any,
        *,
        trace_builder: TraceBuilder,
        stage_params: dict[str, Any] | None = None,  # noqa: ARG002
    ) -> str:
        """Run the agentic loop, emit spans, save trajectory artifact."""
        goal = str(prompt)
        loop = AgenticLoop(
            executor=self._executor,
            brain=self._brain,
            max_steps=self._max_steps,
            timeout_seconds=self._timeout,
        )
        trajectory = loop.run(goal)
        self.last_trajectory = trajectory

        # --- Emit one span per trajectory step ----------------------------
        for step in trajectory.steps:
            trace_builder.add_span(
                {
                    "name": f"computer_use.{step.action.type.value}",
                    "kind": "tool",
                    "attributes": {
                        "step": step.observation.step,
                        "action": step.action.model_dump(exclude_none=True),
                        "ok": step.result.ok,
                        "reasoning": step.action.reasoning or "",
                    },
                    "status": "ok" if step.result.ok else "error",
                }
            )

        # --- Persist trajectory to a temp dir and attach as artifact ------
        owned = Path(tempfile.mkdtemp(prefix="chimera-computer-use-"))
        self._owned_tmp_dir = owned
        traj_path = owned / "trajectory.json"
        save_trajectory(trajectory, traj_path)
        # TraceBuilder.add_artifact(key: str, path: Path) — NOT a dict.
        trace_builder.add_artifact("trajectory", traj_path)

        # --- Build return value --------------------------------------------
        summary = trajectory.steps[-1].action.summary if trajectory.steps else None
        return summary or f"computer-use loop ended: {trajectory.outcome.value}"

    def teardown(self) -> None:
        """Remove the temp dir we created (unless CHIMERA_KEEP_ARTIFACTS=1)."""
        owned = self._owned_tmp_dir
        self._owned_tmp_dir = None
        if owned is None:
            return
        if os.environ.get("CHIMERA_KEEP_ARTIFACTS", "").strip() == "1":
            return
        if owned.exists() and is_under_tmp_root(owned):
            shutil.rmtree(owned, ignore_errors=True)
