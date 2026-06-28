from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from chimera.computer_use.models import Action, Observation, TrajectoryStep


@runtime_checkable
class Brain(Protocol):
    """Decides the next action from the goal, current observation, and history."""

    def decide(
        self,
        goal: str,
        observation: Observation,
        history: Sequence[TrajectoryStep],
    ) -> Action: ...
