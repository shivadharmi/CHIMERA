from __future__ import annotations

import enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ActionType(str, enum.Enum):
    CLICK = "click"
    DOUBLE_CLICK = "double_click"
    MOVE = "move"
    DRAG = "drag"
    SCROLL = "scroll"
    TYPE = "type"
    KEY = "key"
    WAIT = "wait"
    DONE = "done"


class Action(BaseModel):
    """A single primitive UI action. Coordinates are logical points."""

    model_config = ConfigDict(frozen=True)

    type: ActionType
    x: int | None = None
    y: int | None = None
    to_x: int | None = None
    to_y: int | None = None
    button: str = "left"
    dx: int = 0
    dy: int = 0
    text: str | None = None
    chord: str | None = None
    seconds: float | None = None
    summary: str | None = None
    reasoning: str | None = None


class ScreenshotRef(BaseModel):
    model_config = ConfigDict(frozen=True)

    path: str
    width: int
    height: int
    scale_factor: float = 1.0


class Observation(BaseModel):
    model_config = ConfigDict(frozen=True)

    step: int
    screenshot: ScreenshotRef
    ax_digest: str | None = None
    screen_width: int
    screen_height: int


class ActionResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    ok: bool
    error: str | None = None
    detail: dict[str, Any] = Field(default_factory=dict)


class TrajectoryStep(BaseModel):
    model_config = ConfigDict(frozen=True)

    observation: Observation
    action: Action
    result: ActionResult


class Outcome(str, enum.Enum):
    COMPLETED = "completed"
    MAX_STEPS = "max_steps"
    TIMEOUT = "timeout"
    ERROR = "error"


class Trajectory(BaseModel):
    model_config = ConfigDict(frozen=True)

    goal: str
    steps: tuple[TrajectoryStep, ...] = ()
    outcome: Outcome | None = None
    started_at: str | None = None
    finished_at: str | None = None

    def with_step(self, step: TrajectoryStep) -> "Trajectory":
        return self.model_copy(update={"steps": (*self.steps, step)})

    def finalize(self, outcome: Outcome, finished_at: str | None = None) -> "Trajectory":
        return self.model_copy(update={"outcome": outcome, "finished_at": finished_at})
