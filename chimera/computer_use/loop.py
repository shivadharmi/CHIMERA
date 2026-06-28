from __future__ import annotations

import time

from chimera.computer_use.brain import Brain
from chimera.computer_use.executor import ComputerExecutor
from chimera.computer_use.models import (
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
    ) -> None:
        self._executor = executor
        self._brain = brain
        self._max_steps = max_steps
        self._timeout = timeout_seconds
        self._clock = clock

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
            action = self._brain.decide(goal, obs, traj.steps)
            result = self._executor.apply(action)
            traj = traj.with_step(
                TrajectoryStep(observation=obs, action=action, result=result)
            )
            if action.type is ActionType.DONE:
                outcome = Outcome.COMPLETED
                break
            step += 1
        return traj.finalize(outcome)
