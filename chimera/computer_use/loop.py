from __future__ import annotations

import time

from chimera.computer_use.brain import Brain
from chimera.computer_use.executor import ComputerExecutor
from chimera.computer_use.models import (
    ActionResult,
    ActionType,
    Outcome,
    Trajectory,
    TrajectoryStep,
)


class AgenticLoop:
    """perceive -> think -> act controller, bounded by max_steps and wall-clock."""

    def __init__(
        self,
        *,
        executor: ComputerExecutor,
        brain: Brain,
        max_steps: int = 25,
        timeout_seconds: float | None = None,
        clock=time.monotonic,
        sleeper=time.sleep,
    ) -> None:
        self._executor = executor
        self._brain = brain
        self._max_steps = max_steps
        self._timeout = timeout_seconds
        self._clock = clock
        self._sleeper = sleeper

    def run(self, goal: str) -> Trajectory:
        traj = Trajectory(goal=goal)
        deadline = (self._clock() + self._timeout) if self._timeout else None
        step = 0
        outcome = Outcome.MAX_STEPS
        while step < self._max_steps:
            if deadline is not None and self._clock() >= deadline:
                outcome = Outcome.TIMEOUT
                break
            obs = self._executor.observe(step)
            # A brain that raises (bad API call, malformed tool output) ends the
            # run with ERROR rather than crashing the caller.
            try:
                action = self._brain.decide(goal, obs, traj.steps)
            except Exception:  # noqa: BLE001 - surface as ERROR outcome, never crash
                outcome = Outcome.ERROR
                break
            # An executor primitive that raises (RPC failure) is recorded as a
            # failed step and ends the run with ERROR.
            try:
                result = self._executor.apply(action)
            except Exception as exc:  # noqa: BLE001
                traj = traj.with_step(
                    TrajectoryStep(
                        observation=obs,
                        action=action,
                        result=ActionResult(ok=False, error=str(exc)),
                    )
                )
                outcome = Outcome.ERROR
                break
            traj = traj.with_step(
                TrajectoryStep(observation=obs, action=action, result=result)
            )
            if action.type is ActionType.DONE:
                outcome = Outcome.COMPLETED
                break
            # Honor an explicit WAIT so a brain can let the UI settle before the
            # next observation (e.g. waiting for a dialog to render).
            if action.type is ActionType.WAIT and action.seconds:
                self._sleeper(action.seconds)
            step += 1
        return traj.finalize(outcome)
