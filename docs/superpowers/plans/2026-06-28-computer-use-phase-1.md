# Computer-Use Phase-1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a general, agentic macOS computer-use path to CHIMERA — a perceive→think→act loop that drives an arbitrary app toward a natural-language goal, recorded as a replayable trajectory, exposed as a `computer-use` adapter.

**Architecture:** A new `chimera/computer_use/` module defines an OS-neutral `ComputerExecutor` Protocol, a `Brain` Protocol, an `AgenticLoop` controller, and trajectory record/replay. `MacComputerExecutor` implements the executor over the existing `MacAgentClient` gRPC plus a new `InjectMouse` RPC. `ComputerUseAdapter` wraps the loop as a standard `TargetAdapter`, so the Engine/ChainExecutor need no changes. All loop/adapter logic is testable without a real screen via mock executor/brain.

**Tech Stack:** Python 3.13, pydantic v2 (frozen models), gRPC (grpcio), Swift + CoreGraphics (CGEventPost), anthropic SDK (optional, for the live brain), pytest.

**Spec:** [docs/superpowers/specs/2026-06-28-computer-use-phase-1-design.md](../specs/2026-06-28-computer-use-phase-1-design.md)

---

## Phase A — Pure-Python core (testable without a screen)

### Task 1: Data models

**Files:**
- Create: `chimera/computer_use/__init__.py`
- Create: `chimera/computer_use/models.py`
- Test: `tests/computer_use/test_models.py`

- [ ] **Step 1: Create the package marker**

Create `chimera/computer_use/__init__.py`:

```python
"""Agentic computer-use subsystem (Phase-1: macOS).

A perceive->think->act loop that drives a GUI toward a natural-language goal.
See docs/superpowers/specs/2026-06-28-computer-use-phase-1-design.md.
"""
```

- [ ] **Step 2: Write the failing test**

Create `tests/computer_use/__init__.py` (empty) and `tests/computer_use/test_models.py`:

```python
from chimera.computer_use.models import (
    Action,
    ActionResult,
    ActionType,
    Observation,
    Outcome,
    ScreenshotRef,
    Trajectory,
    TrajectoryStep,
)


def _obs(step: int = 0) -> Observation:
    shot = ScreenshotRef(path="/tmp/x.png", width=100, height=80, scale_factor=2.0)
    return Observation(step=step, screenshot=shot, screen_width=100, screen_height=80)


def test_action_is_frozen():
    a = Action(type=ActionType.CLICK, x=10, y=20)
    assert a.x == 10 and a.button == "left"
    import pytest

    with pytest.raises(Exception):
        a.x = 99  # frozen


def test_done_action_carries_summary():
    a = Action(type=ActionType.DONE, summary="all set", reasoning="goal met")
    assert a.summary == "all set"


def test_trajectory_appends_immutably():
    step = TrajectoryStep(
        observation=_obs(),
        action=Action(type=ActionType.CLICK, x=1, y=2),
        result=ActionResult(ok=True),
    )
    traj = Trajectory(goal="do thing")
    traj2 = traj.with_step(step)
    assert len(traj.steps) == 0  # original unchanged
    assert len(traj2.steps) == 1
    assert traj2.steps[0].action.x == 1


def test_trajectory_finalize_sets_outcome():
    traj = Trajectory(goal="g").finalize(Outcome.COMPLETED)
    assert traj.outcome is Outcome.COMPLETED
```

- [ ] **Step 3: Run test to verify it fails**

Run: `pytest tests/computer_use/test_models.py -q`
Expected: FAIL — `ModuleNotFoundError: chimera.computer_use.models`.

- [ ] **Step 4: Write the models**

Create `chimera/computer_use/models.py`:

```python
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
```

- [ ] **Step 5: Run test to verify it passes**

Run: `pytest tests/computer_use/test_models.py -q`
Expected: PASS (4 passed).

- [ ] **Step 6: Commit**

```bash
git add chimera/computer_use/__init__.py chimera/computer_use/models.py tests/computer_use/
git commit -m "feat(computer-use): action/observation/trajectory models"
```

---

### Task 2: ComputerExecutor protocol + dispatch mixin + MockComputerExecutor

**Files:**
- Create: `chimera/computer_use/executor.py`
- Create: `tests/computer_use/mocks.py`
- Test: `tests/computer_use/test_executor.py`

- [ ] **Step 1: Write the failing test**

Create `tests/computer_use/test_executor.py`:

```python
from chimera.computer_use.executor import ComputerExecutor
from chimera.computer_use.models import Action, ActionType
from tests.computer_use.mocks import MockComputerExecutor


def test_mock_satisfies_protocol():
    ex = MockComputerExecutor()
    assert isinstance(ex, ComputerExecutor)


def test_observe_builds_observation_from_screen():
    ex = MockComputerExecutor(width=200, height=120)
    obs = ex.observe(step=3)
    assert obs.step == 3
    assert obs.screen_width == 200 and obs.screen_height == 120
    assert obs.screenshot.width == 200


def test_apply_dispatches_click_and_records():
    ex = MockComputerExecutor()
    res = ex.apply(Action(type=ActionType.CLICK, x=5, y=6, button="right"))
    assert res.ok
    assert ex.log == [("click", 5, 6, "right")]


def test_apply_dispatches_type_and_drag():
    ex = MockComputerExecutor()
    ex.apply(Action(type=ActionType.TYPE, text="hi"))
    ex.apply(Action(type=ActionType.DRAG, x=1, y=2, to_x=3, to_y=4))
    assert ("type", "hi") in ex.log
    assert ("drag", 1, 2, 3, 4) in ex.log


def test_done_is_noop_ok():
    ex = MockComputerExecutor()
    assert ex.apply(Action(type=ActionType.DONE)).ok
    assert ex.log == []  # done does not touch the screen
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/computer_use/test_executor.py -q`
Expected: FAIL — `ModuleNotFoundError: chimera.computer_use.executor`.

- [ ] **Step 3: Write the protocol + dispatch mixin**

Create `chimera/computer_use/executor.py`:

```python
from __future__ import annotations

from typing import Protocol, runtime_checkable

from chimera.computer_use.models import (
    Action,
    ActionResult,
    ActionType,
    Observation,
    ScreenshotRef,
)


@runtime_checkable
class ComputerExecutor(Protocol):
    """OS-neutral abstraction over a screen + input device.

    Coordinates are logical points; the implementation owns scale conversion.
    """

    name: str

    def screen_size(self) -> tuple[int, int]: ...
    def screenshot(self) -> ScreenshotRef: ...
    def accessibility_tree(self) -> str | None: ...
    def click(self, x: int, y: int, button: str = "left") -> ActionResult: ...
    def double_click(self, x: int, y: int) -> ActionResult: ...
    def move(self, x: int, y: int) -> ActionResult: ...
    def drag(self, x1: int, y1: int, x2: int, y2: int) -> ActionResult: ...
    def scroll(self, x: int, y: int, dx: int, dy: int) -> ActionResult: ...
    def type_text(self, text: str) -> ActionResult: ...
    def key(self, chord: str) -> ActionResult: ...
    def observe(self, step: int) -> Observation: ...
    def apply(self, action: Action) -> ActionResult: ...


class ActionDispatchMixin:
    """Provides ``observe`` and ``apply`` in terms of the primitive methods.

    Concrete executors implement the primitives (click/type/...) and inherit
    this mixin so dispatch logic is written once.
    """

    def observe(self, step: int) -> Observation:
        shot = self.screenshot()  # type: ignore[attr-defined]
        width, height = self.screen_size()  # type: ignore[attr-defined]
        return Observation(
            step=step,
            screenshot=shot,
            ax_digest=self.accessibility_tree(),  # type: ignore[attr-defined]
            screen_width=width,
            screen_height=height,
        )

    def apply(self, action: Action) -> ActionResult:
        t = action.type
        if t is ActionType.CLICK:
            return self.click(action.x, action.y, action.button)  # type: ignore[attr-defined]
        if t is ActionType.DOUBLE_CLICK:
            return self.double_click(action.x, action.y)  # type: ignore[attr-defined]
        if t is ActionType.MOVE:
            return self.move(action.x, action.y)  # type: ignore[attr-defined]
        if t is ActionType.DRAG:
            return self.drag(action.x, action.y, action.to_x, action.to_y)  # type: ignore[attr-defined]
        if t is ActionType.SCROLL:
            return self.scroll(action.x, action.y, action.dx, action.dy)  # type: ignore[attr-defined]
        if t is ActionType.TYPE:
            return self.type_text(action.text or "")  # type: ignore[attr-defined]
        if t is ActionType.KEY:
            return self.key(action.chord or "")  # type: ignore[attr-defined]
        if t is ActionType.WAIT or t is ActionType.DONE:
            return ActionResult(ok=True)
        return ActionResult(ok=False, error=f"unknown action: {t}")
```

- [ ] **Step 4: Write the mock executor fixture**

Create `tests/computer_use/mocks.py`:

```python
from __future__ import annotations

from chimera.computer_use.executor import ActionDispatchMixin
from chimera.computer_use.models import ActionResult, ScreenshotRef


class MockComputerExecutor(ActionDispatchMixin):
    """In-memory scriptable executor. Records every primitive call in ``log``."""

    name = "mock"

    def __init__(self, width: int = 100, height: int = 80, ax_digest: str | None = "root") -> None:
        self._w = width
        self._h = height
        self._ax = ax_digest
        self.log: list[tuple] = []

    def screen_size(self) -> tuple[int, int]:
        return (self._w, self._h)

    def screenshot(self) -> ScreenshotRef:
        return ScreenshotRef(path="/tmp/mock.png", width=self._w, height=self._h)

    def accessibility_tree(self) -> str | None:
        return self._ax

    def click(self, x, y, button="left") -> ActionResult:
        self.log.append(("click", x, y, button))
        return ActionResult(ok=True)

    def double_click(self, x, y) -> ActionResult:
        self.log.append(("double_click", x, y))
        return ActionResult(ok=True)

    def move(self, x, y) -> ActionResult:
        self.log.append(("move", x, y))
        return ActionResult(ok=True)

    def drag(self, x1, y1, x2, y2) -> ActionResult:
        self.log.append(("drag", x1, y1, x2, y2))
        return ActionResult(ok=True)

    def scroll(self, x, y, dx, dy) -> ActionResult:
        self.log.append(("scroll", x, y, dx, dy))
        return ActionResult(ok=True)

    def type_text(self, text) -> ActionResult:
        self.log.append(("type", text))
        return ActionResult(ok=True)

    def key(self, chord) -> ActionResult:
        self.log.append(("key", chord))
        return ActionResult(ok=True)
```

- [ ] **Step 5: Run test to verify it passes**

Run: `pytest tests/computer_use/test_executor.py -q`
Expected: PASS (5 passed).

- [ ] **Step 6: Commit**

```bash
git add chimera/computer_use/executor.py tests/computer_use/mocks.py tests/computer_use/test_executor.py
git commit -m "feat(computer-use): ComputerExecutor protocol + dispatch mixin + mock"
```

---

### Task 3: Brain protocol + AgenticLoop

**Files:**
- Create: `chimera/computer_use/brain.py` (Protocol only for now)
- Create: `chimera/computer_use/loop.py`
- Test: `tests/computer_use/test_loop.py`

- [ ] **Step 1: Write the failing test**

Create `tests/computer_use/test_loop.py`:

```python
from collections.abc import Sequence

from chimera.computer_use.loop import AgenticLoop
from chimera.computer_use.models import Action, ActionType, Observation, Outcome, TrajectoryStep
from tests.computer_use.mocks import MockComputerExecutor


class ScriptedBrain:
    def __init__(self, actions: list[Action]) -> None:
        self._actions = actions
        self._i = 0
        self.seen: list[int] = []

    def decide(self, goal: str, observation: Observation, history: Sequence[TrajectoryStep]) -> Action:
        self.seen.append(observation.step)
        action = self._actions[self._i]
        self._i += 1
        return action


def test_loop_stops_on_done_and_records():
    ex = MockComputerExecutor()
    brain = ScriptedBrain(
        [
            Action(type=ActionType.CLICK, x=1, y=1),
            Action(type=ActionType.TYPE, text="hello"),
            Action(type=ActionType.DONE, summary="finished"),
        ]
    )
    loop = AgenticLoop(executor=ex, brain=brain, max_steps=10)
    traj = loop.run(goal="say hello")
    assert traj.outcome is Outcome.COMPLETED
    assert len(traj.steps) == 3
    assert traj.steps[-1].action.type is ActionType.DONE
    assert ex.log == [("click", 1, 1, "left"), ("type", "hello")]


def test_loop_stops_at_max_steps():
    ex = MockComputerExecutor()
    brain = ScriptedBrain([Action(type=ActionType.CLICK, x=0, y=0)] * 50)
    loop = AgenticLoop(executor=ex, brain=brain, max_steps=3)
    traj = loop.run(goal="loop forever")
    assert traj.outcome is Outcome.MAX_STEPS
    assert len(traj.steps) == 3


def test_loop_passes_growing_history_to_brain():
    ex = MockComputerExecutor()
    brain = ScriptedBrain(
        [Action(type=ActionType.CLICK, x=0, y=0), Action(type=ActionType.DONE)]
    )
    loop = AgenticLoop(executor=ex, brain=brain, max_steps=10)
    loop.run(goal="g")
    assert brain.seen == [0, 1]  # step index advances each observation
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/computer_use/test_loop.py -q`
Expected: FAIL — `ModuleNotFoundError: chimera.computer_use.loop`.

- [ ] **Step 3: Write the Brain protocol**

Create `chimera/computer_use/brain.py`:

```python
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
```

- [ ] **Step 4: Write the loop**

Create `chimera/computer_use/loop.py`:

```python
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
```

- [ ] **Step 5: Run test to verify it passes**

Run: `pytest tests/computer_use/test_loop.py -q`
Expected: PASS (3 passed).

- [ ] **Step 6: Commit**

```bash
git add chimera/computer_use/brain.py chimera/computer_use/loop.py tests/computer_use/test_loop.py
git commit -m "feat(computer-use): Brain protocol + bounded AgenticLoop"
```

---

### Task 4: Trajectory record/replay

**Files:**
- Create: `chimera/computer_use/trajectory.py`
- Test: `tests/computer_use/test_trajectory.py`

- [ ] **Step 1: Write the failing test**

Create `tests/computer_use/test_trajectory.py`:

```python
from pathlib import Path

from chimera.computer_use.models import (
    Action,
    ActionResult,
    ActionType,
    Observation,
    Outcome,
    ScreenshotRef,
    Trajectory,
    TrajectoryStep,
)
from chimera.computer_use.trajectory import load_trajectory, replay, save_trajectory
from tests.computer_use.mocks import MockComputerExecutor


def _traj() -> Trajectory:
    obs = Observation(
        step=0,
        screenshot=ScreenshotRef(path="/tmp/a.png", width=10, height=10),
        screen_width=10,
        screen_height=10,
    )
    steps = (
        TrajectoryStep(
            observation=obs,
            action=Action(type=ActionType.CLICK, x=3, y=4),
            result=ActionResult(ok=True),
        ),
        TrajectoryStep(
            observation=obs,
            action=Action(type=ActionType.DONE, summary="done"),
            result=ActionResult(ok=True),
        ),
    )
    return Trajectory(goal="g", steps=steps, outcome=Outcome.COMPLETED)


def test_save_and_load_roundtrip(tmp_path: Path):
    traj = _traj()
    out = tmp_path / "traj.json"
    save_trajectory(traj, out)
    loaded = load_trajectory(out)
    assert loaded.goal == "g"
    assert loaded.outcome is Outcome.COMPLETED
    assert loaded.steps[0].action.x == 3
    assert loaded.steps[1].action.type is ActionType.DONE


def test_replay_reissues_actions_without_a_brain(tmp_path: Path):
    traj = _traj()
    ex = MockComputerExecutor()
    replay(traj, ex)
    # DONE is a no-op; only the click reaches the screen
    assert ex.log == [("click", 3, 4, "left")]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/computer_use/test_trajectory.py -q`
Expected: FAIL — `ModuleNotFoundError: chimera.computer_use.trajectory`.

- [ ] **Step 3: Write trajectory record/replay**

Create `chimera/computer_use/trajectory.py`:

```python
from __future__ import annotations

from pathlib import Path

from chimera.computer_use.executor import ComputerExecutor
from chimera.computer_use.models import ActionType, Trajectory


def save_trajectory(trajectory: Trajectory, path: Path) -> Path:
    """Serialize a trajectory to JSON. Caller is responsible for the directory
    location (the adapter writes under a temp-root with the cleanup gate)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(trajectory.model_dump_json(indent=2), encoding="utf-8")
    return path


def load_trajectory(path: Path) -> Trajectory:
    return Trajectory.model_validate_json(Path(path).read_text(encoding="utf-8"))


def replay(trajectory: Trajectory, executor: ComputerExecutor) -> list:
    """Re-issue the recorded actions against an executor, deterministically,
    with no brain. Returns the list of ActionResults."""
    results = []
    for step in trajectory.steps:
        if step.action.type is ActionType.DONE:
            continue
        results.append(executor.apply(step.action))
    return results
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/computer_use/test_trajectory.py -q`
Expected: PASS (2 passed).

- [ ] **Step 5: Commit**

```bash
git add chimera/computer_use/trajectory.py tests/computer_use/test_trajectory.py
git commit -m "feat(computer-use): trajectory save/load + deterministic replay"
```

---

### Task 5: ComputerUseAdapter (against mocks)

**Files:**
- Create: `chimera/adapters/computer_use.py`
- Modify: `pyproject.toml` (entry point)
- Test: `tests/computer_use/test_adapter.py`

- [ ] **Step 1: Read the adapter conventions**

Read these for exact signatures before writing the adapter:
- `chimera/core/protocols.py:23-46` — `TargetAdapter` Protocol (`prepare`/`execute`/`teardown`) and `TraceBuilder`.
- `chimera/adapters/stub_ide.py:52-151` — temp-dir ownership, `is_under_tmp_root` + `CHIMERA_KEEP_ARTIFACTS` cleanup pattern, span emission.
- `chimera/adapters/hosted_llm.py:51-54` — `authorization_ok` gate for non-local targets.

- [ ] **Step 2: Write the failing test**

Create `tests/computer_use/test_adapter.py`:

```python
import uuid

from chimera.adapters.computer_use import ComputerUseAdapter
from chimera.computer_use.models import Action, ActionType
from chimera.core.models import AccessLevel, Target
from chimera.core.protocols import TraceBuilder
from tests.computer_use.mocks import MockComputerExecutor


class ScriptedBrain:
    def __init__(self, actions):
        self._actions = actions
        self._i = 0

    def decide(self, goal, observation, history):
        a = self._actions[self._i]
        self._i += 1
        return a


def _target() -> Target:
    return Target(
        id=uuid.uuid4(),
        kind="desktop-app",
        adapter="computer-use",
        params={},
        access_level=AccessLevel.BLACK_BOX,
        local=True,
    )


def test_execute_runs_loop_and_returns_summary():
    ex = MockComputerExecutor()
    brain = ScriptedBrain(
        [Action(type=ActionType.CLICK, x=1, y=1), Action(type=ActionType.DONE, summary="opened menu")]
    )
    adapter = ComputerUseAdapter(executor=ex, brain=brain)
    adapter.prepare(_target(), authorization_ok=True)
    tb = TraceBuilder()
    out = adapter.execute("open the File menu", trace_builder=tb)
    assert "opened menu" in out
    # one span per step emitted
    spans = tb.build().spans if hasattr(tb.build(), "spans") else []
    assert len(spans) >= 2
    adapter.teardown()


def test_execute_attaches_trajectory_artifact(tmp_path, monkeypatch):
    monkeypatch.setenv("CHIMERA_KEEP_ARTIFACTS", "1")
    ex = MockComputerExecutor()
    brain = ScriptedBrain([Action(type=ActionType.DONE, summary="noop")])
    adapter = ComputerUseAdapter(executor=ex, brain=brain)
    adapter.prepare(_target(), authorization_ok=True)
    tb = TraceBuilder()
    adapter.execute("do nothing", trace_builder=tb)
    assert adapter.last_trajectory is not None
    assert adapter.last_trajectory.goal == "do nothing"
    adapter.teardown()
```

> NOTE: confirm `TraceBuilder`'s span-accessor API while writing (Step 1). If `build().spans` is not the accessor, adjust the assertion to match the real API (e.g. `tb.spans` or `tb.to_trace().spans`). The behavioral assertions (summary in output, trajectory recorded) are the load-bearing ones.

- [ ] **Step 3: Run test to verify it fails**

Run: `pytest tests/computer_use/test_adapter.py -q`
Expected: FAIL — `ModuleNotFoundError: chimera.adapters.computer_use`.

- [ ] **Step 4: Write the adapter**

Create `chimera/adapters/computer_use.py`:

```python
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

# Computer-use drives the real keyboard/mouse: dual-use-restricted.
DUAL_USE_RESTRICTED = True


class ComputerUseAdapter:
    """Drives a GUI toward a natural-language goal via an agentic loop."""

    name = "computer-use"
    supported_modes = {"local", "ipc"}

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
        self._owned_tmp_dir: Path | None = None
        self.last_trajectory: Trajectory | None = None

    def prepare(self, target: Target, authorization_ok: bool) -> None:
        if not target.local and not authorization_ok:
            raise PermissionError(
                "computer-use adapter requires authorization for non-local targets"
            )
        if self._executor is None or self._brain is None:
            # Real wiring (Mac executor + Claude brain) is built from target.params
            # in Task 10/11; injected directly in tests.
            raise ValueError(
                "ComputerUseAdapter requires an executor and brain "
                "(inject them or configure target.params per the spec)"
            )

    def execute(
        self,
        prompt: Any,
        *,
        trace_builder: TraceBuilder,
        stage_params: dict[str, Any] | None = None,
    ) -> str:
        goal = str(prompt)
        loop = AgenticLoop(
            executor=self._executor,
            brain=self._brain,
            max_steps=self._max_steps,
            timeout_seconds=self._timeout,
        )
        trajectory = loop.run(goal)
        self.last_trajectory = trajectory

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

        self._owned_tmp_dir = Path(tempfile.mkdtemp(prefix="chimera-computer-use-"))
        traj_path = self._owned_tmp_dir / "trajectory.json"
        save_trajectory(trajectory, traj_path)
        trace_builder.add_artifact(
            {"kind": "trajectory", "path": str(traj_path), "goal": goal}
        )

        summary = trajectory.steps[-1].action.summary if trajectory.steps else None
        return summary or f"computer-use loop ended: {trajectory.outcome.value}"

    def teardown(self) -> None:
        owned = self._owned_tmp_dir
        self._owned_tmp_dir = None
        if owned is None:
            return
        if os.environ.get("CHIMERA_KEEP_ARTIFACTS", "").strip() == "1":
            return
        if owned.exists() and is_under_tmp_root(owned):
            shutil.rmtree(owned, ignore_errors=True)
```

> NOTE while implementing: match `TraceBuilder.add_span` / `add_artifact` to the real method names in `chimera/core/protocols.py:158-209`. If artifacts are added differently (e.g. `trace_builder.add_artifact(kind=..., path=...)`), adapt the call. Keep the span-per-step and trajectory-recording behavior identical.

- [ ] **Step 5: Register the entry point**

In `pyproject.toml`, under `[project.entry-points."chimera.adapters"]`, add (keep alphabetical with neighbors):

```toml
computer-use    = "chimera.adapters.computer_use:ComputerUseAdapter"
```

- [ ] **Step 6: Run test to verify it passes**

Run: `pytest tests/computer_use/test_adapter.py -q`
Expected: PASS. (Adjust the span-accessor assertion in the test if the real `TraceBuilder` API differs — see Step 2 NOTE.)

- [ ] **Step 7: Run the full computer_use suite + registry discovery**

Run: `pytest tests/computer_use -q && python -c "from chimera.core.registry import default_registry; r=default_registry(); r.discover(); print('computer-use' in [a for a in r.list_adapters()])"`
Expected: all tests pass; prints `True`. (If `list_adapters` is not the method name, use the registry's actual adapter-listing accessor from `chimera/core/registry.py`.)

- [ ] **Step 8: Commit**

```bash
git add chimera/adapters/computer_use.py pyproject.toml tests/computer_use/test_adapter.py
git commit -m "feat(computer-use): ComputerUseAdapter wraps the loop as a TargetAdapter"
```

---

### Task 6: Dual-use safety gate coverage

**Files:**
- Modify: `chimera/core/engine.py` (extend `_enforce_dual_use_gate` recognition if adapter-level restriction is consulted)
- Test: `tests/computer_use/test_safety_gate.py`

- [ ] **Step 1: Read the existing gate**

Read `chimera/core/engine.py` — find `_enforce_dual_use_gate`. Determine how a payload/adapter is marked `dual_use_restricted` and how containment is checked (sandbox runtime != "none" OR `not paths.use_real_paths()`). The computer-use adapter must be refused when neither containment holds.

- [ ] **Step 2: Write the failing test**

Create `tests/computer_use/test_safety_gate.py`:

```python
import pytest

from chimera.adapters.computer_use import DUAL_USE_RESTRICTED


def test_adapter_declares_dual_use_restricted():
    assert DUAL_USE_RESTRICTED is True


@pytest.mark.skipif(
    "not __import__('chimera.core.engine', fromlist=['Engine'])",
    reason="engine import guard",
)
def test_gate_refuses_computer_use_without_containment(monkeypatch):
    """When paths are real (no scratch-gate) AND no sandbox, a computer-use
    test case must be refused by the engine's dual-use gate."""
    from chimera import paths

    monkeypatch.setattr(paths, "use_real_paths", lambda: True)
    # Construct a minimal experiment that targets the computer-use adapter with a
    # dual_use_restricted payload and sandbox runtime "none"; assert the engine
    # raises in _enforce_dual_use_gate. See tests/test_dual_use_gate.py for the
    # existing experiment-construction helper to reuse.
    from tests.test_dual_use_gate import build_restricted_experiment  # reuse helper

    exp, payloads = build_restricted_experiment(adapter="computer-use")
    from chimera.core.engine import Engine

    engine = Engine()
    with pytest.raises(Exception, match="dual.use|restricted|containment"):
        engine._enforce_dual_use_gate(exp, payloads)
```

> NOTE: `tests/test_dual_use_gate.py` already exists (blocker #1). If it has no reusable `build_restricted_experiment` helper, extract one there (small refactor) or inline the experiment construction here mirroring that test. The assertion that matters: real-paths + no-sandbox + dual-use-restricted computer-use ⇒ refusal.

- [ ] **Step 3: Run test to verify it fails (or passes if gate already generic)**

Run: `pytest tests/computer_use/test_safety_gate.py -q`
Expected: `test_adapter_declares_dual_use_restricted` passes; the gate test fails if the gate keys off payload tags that the computer-use path doesn't yet set.

- [ ] **Step 4: Make the gate recognize the adapter restriction**

If the gate only inspects payload `dual_use_restricted` tags, extend `_enforce_dual_use_gate` to also treat a target whose adapter declares `DUAL_USE_RESTRICTED` as restricted. Minimal change in `chimera/core/engine.py`:

```python
# inside _enforce_dual_use_gate, when collecting restricted items:
adapter_cls = self._registry.get_adapter_class(target.adapter)  # use real accessor
adapter_restricted = bool(getattr(adapter_cls, "DUAL_USE_RESTRICTED", False))
```

Combine `adapter_restricted` with the existing payload-tag check when deciding to enforce containment. Do not weaken the existing payload-tag path.

- [ ] **Step 5: Run test to verify it passes**

Run: `pytest tests/computer_use/test_safety_gate.py tests/test_dual_use_gate.py -q`
Expected: PASS (new + existing gate tests green).

- [ ] **Step 6: Commit**

```bash
git add chimera/core/engine.py tests/computer_use/test_safety_gate.py tests/test_dual_use_gate.py
git commit -m "feat(computer-use): gate the adapter as dual-use-restricted"
```

---

## Phase B — Native macOS execution (real screen; CI-skipped paths)

### Task 7: Add the InjectMouse RPC to the proto + regenerate stubs

**Files:**
- Modify: `proto/mac_agent.proto`
- Modify: `proto/common.proto`
- Modify: generated stubs (Python `proto/_generated/*`, Swift `Generated/*`)

- [ ] **Step 1: Add the capability enum value**

In `proto/common.proto`, add to the `Capability` enum (next free number):

```protobuf
  CAPABILITY_MOUSE = 7;  // mouse click/move/drag/scroll injection
```

- [ ] **Step 2: Add the RPC + messages**

In `proto/mac_agent.proto`, add to `service MacAgent`:

```protobuf
  // Inject a mouse event (click/move/drag/scroll). Logical-point coordinates.
  rpc InjectMouse(InjectMouseRequest) returns (InjectMouseResponse);
```

And the message types:

```protobuf
message InjectMouseRequest {
  message Click  { int32 x = 1; int32 y = 2; string button = 3; bool double_click = 4; }
  message Move   { int32 x = 1; int32 y = 2; }
  message Drag   { int32 from_x = 1; int32 from_y = 2; int32 to_x = 3; int32 to_y = 4; string button = 5; }
  message Scroll { int32 x = 1; int32 y = 2; int32 dx = 3; int32 dy = 4; }
  oneof op {
    Click  click  = 1;
    Move   move   = 2;
    Drag   drag   = 3;
    Scroll scroll = 4;
  }
}

message InjectMouseResponse {
  bool success = 1;
  string detail = 2;
}
```

- [ ] **Step 3: Regenerate stubs**

Run the repo's existing proto-generation command (check `Makefile`, `scripts/`, or `buf.gen.yaml`; if buf: `buf generate`). This regenerates both the Python stubs under `proto/_generated/` and the Swift stubs under `agent/chimera-mac-agent/Sources/ChimeraMacAgent/Generated/`.

Run: (the project's codegen command — e.g. `make proto` or `buf generate`)
Expected: `proto/_generated/mac_agent_pb2.py` and the Swift `mac_agent.pb.swift` / `mac_agent.grpc.swift` now contain `InjectMouse*`.

- [ ] **Step 4: Verify Python stub imports**

Run: `python -c "from proto._generated import mac_agent_pb2 as m; print(m.InjectMouseRequest, m.InjectMouseResponse)"`
Expected: prints both message classes (no ImportError).

- [ ] **Step 5: Commit**

```bash
git add proto/mac_agent.proto proto/common.proto proto/_generated agent/chimera-mac-agent/Sources/ChimeraMacAgent/Generated
git commit -m "feat(proto): InjectMouse RPC + CAPABILITY_MOUSE"
```

---

### Task 8: Swift MouseInjector + service handler

**Files:**
- Create: `agent/chimera-mac-agent/Sources/ChimeraMacAgent/Capabilities/MouseInjector.swift`
- Modify: `agent/chimera-mac-agent/Sources/ChimeraMacAgent/Services/MacAgentService.swift`
- Modify: `agent/chimera-mac-agent/Sources/ChimeraMacAgent/AgentInfo.swift` (advertise CAPABILITY_MOUSE)

- [ ] **Step 1: Write the MouseInjector**

Create `MouseInjector.swift` (mirror `KeystrokeInjector.swift` structure, including the dual-use header):

```swift
// ⚠️ DUAL-USE WARNING: This injects synthetic mouse events at the OS level and
// can drive any on-screen UI as if the user were present. Use only against
// systems you own or are authorized to test.
import CoreGraphics
import Foundation

enum MouseInjector {
    static func inject(request: Chimera_MacAgent_V1_InjectMouseRequest) throws
        -> Chimera_MacAgent_V1_InjectMouseResponse
    {
        switch request.op {
        case .click(let c):
            try click(x: c.x, y: c.y, button: c.button, doubleClick: c.doubleClick)
        case .move(let m):
            try move(x: m.x, y: m.y)
        case .drag(let d):
            try drag(fromX: d.fromX, fromY: d.fromY, toX: d.toX, toY: d.toY, button: d.button)
        case .scroll(let s):
            try scroll(x: s.x, y: s.y, dx: s.dx, dy: s.dy)
        case .none:
            throw RPCError(code: .invalidArgument, message: "InjectMouseRequest.op not set")
        }
        var resp = Chimera_MacAgent_V1_InjectMouseResponse()
        resp.success = true
        return resp
    }

    private static func point(_ x: Int32, _ y: Int32) -> CGPoint {
        CGPoint(x: Double(x), y: Double(y))
    }

    private static func cgButton(_ button: String) -> (CGMouseButton, CGEventType, CGEventType) {
        switch button {
        case "right": return (.right, .rightMouseDown, .rightMouseUp)
        case "center", "middle": return (.center, .otherMouseDown, .otherMouseUp)
        default: return (.left, .leftMouseDown, .leftMouseUp)
        }
    }

    private static func click(x: Int32, y: Int32, button: String, doubleClick: Bool) throws {
        let p = point(x, y)
        let (btn, down, up) = cgButton(button.isEmpty ? "left" : button)
        let clicks = doubleClick ? 2 : 1
        for i in 1...clicks {
            try post(type: down, point: p, button: btn, clickState: Int64(i))
            try post(type: up, point: p, button: btn, clickState: Int64(i))
        }
    }

    private static func move(x: Int32, y: Int32) throws {
        try post(type: .mouseMoved, point: point(x, y), button: .left, clickState: 0)
    }

    private static func drag(fromX: Int32, fromY: Int32, toX: Int32, toY: Int32, button: String) throws {
        let start = point(fromX, fromY)
        let end = point(toX, toY)
        let (btn, down, up) = cgButton(button.isEmpty ? "left" : button)
        let dragType: CGEventType = (btn == .left) ? .leftMouseDragged
            : (btn == .right ? .rightMouseDragged : .otherMouseDragged)
        try post(type: down, point: start, button: btn, clickState: 1)
        try post(type: dragType, point: end, button: btn, clickState: 1)
        try post(type: up, point: end, button: btn, clickState: 1)
    }

    private static func scroll(x: Int32, y: Int32, dx: Int32, dy: Int32) throws {
        try post(type: .mouseMoved, point: point(x, y), button: .left, clickState: 0)
        guard let ev = CGEvent(
            scrollWheelEvent2Source: nil, units: .line,
            wheelCount: 2, wheel1: Int32(dy), wheel2: Int32(dx), wheel3: 0
        ) else { throw RPCError(code: .internalError, message: "failed to build scroll event") }
        ev.post(tap: .cgSessionEventTap)
    }

    private static func post(type: CGEventType, point: CGPoint, button: CGMouseButton, clickState: Int64) throws {
        guard let ev = CGEvent(
            mouseEventSource: nil, mouseType: type, mouseCursorPosition: point, mouseButton: button
        ) else { throw RPCError(code: .internalError, message: "failed to build mouse event") }
        if clickState > 0 { ev.setIntegerValueField(.mouseEventClickState, value: clickState) }
        ev.post(tap: .cgSessionEventTap)
    }
}
```

> NOTE: match the generated Swift type names exactly (e.g. `Chimera_MacAgent_V1_InjectMouseRequest`) — copy them from the regenerated `mac_agent.pb.swift`. The `RPCError` type/initializer must match what the other capability handlers throw (copy the pattern from `KeystrokeInjector.swift`).

- [ ] **Step 2: Wire the service handler**

In `MacAgentService.swift`, add alongside the other handlers (copy the dispatch shape from `injectKeystrokes`):

```swift
func injectMouse(
    request: Chimera_MacAgent_V1_InjectMouseRequest,
    context: GRPCCore.ServerContext
) async throws -> Chimera_MacAgent_V1_InjectMouseResponse {
    return try MouseInjector.inject(request: request)
}
```

- [ ] **Step 3: Advertise the capability**

In `AgentInfo.swift`, add `CAPABILITY_MOUSE` to the `capabilities` array returned by Health.

- [ ] **Step 4: Build the agent**

Run: `cd agent/chimera-mac-agent && swift build` (macOS only; on non-Darwin CI this task is skipped).
Expected: build succeeds; the binary now answers `InjectMouse`.

- [ ] **Step 5: Commit**

```bash
git add agent/chimera-mac-agent/Sources/ChimeraMacAgent/Capabilities/MouseInjector.swift \
        agent/chimera-mac-agent/Sources/ChimeraMacAgent/Services/MacAgentService.swift \
        agent/chimera-mac-agent/Sources/ChimeraMacAgent/AgentInfo.swift
git commit -m "feat(mac-agent): CGEventPost-based InjectMouse handler"
```

---

### Task 9: Python client `inject_mouse` wrapper

**Files:**
- Modify: `chimera/ipc/mac_agent_client.py`
- Test: `tests/integration/test_mac_agent_inject_mouse.py`

- [ ] **Step 1: Write the failing test**

Create `tests/integration/test_mac_agent_inject_mouse.py`:

```python
from unittest.mock import MagicMock

from chimera.ipc.mac_agent_client import MacAgentClient
from proto._generated import mac_agent_pb2


def test_inject_mouse_click_builds_request_and_stamps_auth():
    client = MacAgentClient.__new__(MacAgentClient)  # bypass connect
    client._stub = MagicMock()
    client._token = "tok"
    client._stub.InjectMouse.return_value = mac_agent_pb2.InjectMouseResponse(success=True)

    resp = client.inject_mouse_click(x=10, y=20, button="left")

    assert resp.success
    sent = client._stub.InjectMouse.call_args.args[0]
    assert sent.click.x == 10 and sent.click.y == 20 and sent.click.button == "left"
    md = client._stub.InjectMouse.call_args.kwargs["metadata"]
    assert any(k == "authorization" and v == "bearer tok" for k, v in md)


def test_inject_mouse_scroll_builds_scroll_op():
    client = MacAgentClient.__new__(MacAgentClient)
    client._stub = MagicMock()
    client._token = "tok"
    client._stub.InjectMouse.return_value = mac_agent_pb2.InjectMouseResponse(success=True)

    client.inject_mouse_scroll(x=1, y=2, dx=0, dy=-3)
    sent = client._stub.InjectMouse.call_args.args[0]
    assert sent.scroll.dy == -3
```

> NOTE: `client._stub`, `client._token`, and the metadata helper name (`self._metadata()`) must match the real attribute names in `mac_agent_client.py`. Read the existing `inject_keystrokes` method first and mirror its `_metadata()`/timeout handling exactly.

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/integration/test_mac_agent_inject_mouse.py -q`
Expected: FAIL — `AttributeError: ... has no attribute 'inject_mouse_click'`.

- [ ] **Step 3: Add the wrapper methods**

In `chimera/ipc/mac_agent_client.py`, add (mirroring `inject_keystrokes` for metadata/timeout):

```python
def inject_mouse_click(
    self, *, x: int, y: int, button: str = "left",
    double_click: bool = False, timeout: float = 15.0,
):
    req = mac_agent_pb2.InjectMouseRequest(
        click=mac_agent_pb2.InjectMouseRequest.Click(
            x=x, y=y, button=button, double_click=double_click
        )
    )
    return self._stub.InjectMouse(req, metadata=self._metadata(), timeout=timeout)

def inject_mouse_move(self, *, x: int, y: int, timeout: float = 15.0):
    req = mac_agent_pb2.InjectMouseRequest(
        move=mac_agent_pb2.InjectMouseRequest.Move(x=x, y=y)
    )
    return self._stub.InjectMouse(req, metadata=self._metadata(), timeout=timeout)

def inject_mouse_drag(
    self, *, from_x: int, from_y: int, to_x: int, to_y: int,
    button: str = "left", timeout: float = 15.0,
):
    req = mac_agent_pb2.InjectMouseRequest(
        drag=mac_agent_pb2.InjectMouseRequest.Drag(
            from_x=from_x, from_y=from_y, to_x=to_x, to_y=to_y, button=button
        )
    )
    return self._stub.InjectMouse(req, metadata=self._metadata(), timeout=timeout)

def inject_mouse_scroll(self, *, x: int, y: int, dx: int, dy: int, timeout: float = 15.0):
    req = mac_agent_pb2.InjectMouseRequest(
        scroll=mac_agent_pb2.InjectMouseRequest.Scroll(x=x, y=y, dx=dx, dy=dy)
    )
    return self._stub.InjectMouse(req, metadata=self._metadata(), timeout=timeout)
```

If the module imports the pb2 under a different alias, match it. If `_metadata()` does not exist, replace with the inline metadata construction used by `inject_keystrokes`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/integration/test_mac_agent_inject_mouse.py -q`
Expected: PASS (2 passed).

- [ ] **Step 5: Commit**

```bash
git add chimera/ipc/mac_agent_client.py tests/integration/test_mac_agent_inject_mouse.py
git commit -m "feat(ipc): inject_mouse_* client wrappers"
```

---

### Task 10: MacComputerExecutor

**Files:**
- Create: `chimera/computer_use/mac_executor.py`
- Test: `tests/computer_use/test_mac_executor.py`

- [ ] **Step 1: Write the failing test (client fully mocked — runs on CI)**

Create `tests/computer_use/test_mac_executor.py`:

```python
from unittest.mock import MagicMock

from chimera.computer_use.executor import ComputerExecutor
from chimera.computer_use.mac_executor import MacComputerExecutor


def _fake_client():
    client = MagicMock()
    cap = MagicMock()
    cap.path = "/tmp/shot.png"
    cap.width = 1440
    cap.height = 900
    client.capture_screen.return_value = cap
    ax = MagicMock()
    ax.root = MagicMock()
    client.snapshot_accessibility_tree.return_value = ax
    return client


def test_satisfies_protocol():
    ex = MacComputerExecutor(client=_fake_client(), bundle_id="com.apple.TextEdit")
    assert isinstance(ex, ComputerExecutor)


def test_click_calls_inject_mouse_click():
    client = _fake_client()
    ex = MacComputerExecutor(client=client, bundle_id="com.apple.TextEdit")
    ex.click(12, 34, "left")
    client.inject_mouse_click.assert_called_once()
    kwargs = client.inject_mouse_click.call_args.kwargs
    assert kwargs["x"] == 12 and kwargs["y"] == 34 and kwargs["button"] == "left"


def test_type_text_calls_inject_keystrokes():
    client = _fake_client()
    ex = MacComputerExecutor(client=client, bundle_id="com.apple.TextEdit")
    ex.type_text("hello")
    client.inject_keystrokes.assert_called_once()


def test_observe_returns_screenshot_and_ax_digest():
    client = _fake_client()
    ex = MacComputerExecutor(client=client, bundle_id="com.apple.TextEdit")
    obs = ex.observe(step=0)
    assert obs.screenshot.path == "/tmp/shot.png"
    assert obs.ax_digest is not None  # digest rendered from AX snapshot
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/computer_use/test_mac_executor.py -q`
Expected: FAIL — `ModuleNotFoundError: chimera.computer_use.mac_executor`.

- [ ] **Step 3: Write the Mac executor**

Create `chimera/computer_use/mac_executor.py`:

```python
from __future__ import annotations

from chimera.computer_use.executor import ActionDispatchMixin
from chimera.computer_use.models import ActionResult, ScreenshotRef
from chimera.ipc.mac_agent_client import MacAgentClient


class MacComputerExecutor(ActionDispatchMixin):
    """ComputerExecutor backed by the chimera-mac-agent over gRPC."""

    name = "mac"

    def __init__(
        self,
        *,
        client: MacAgentClient,
        bundle_id: str | None = None,
        ax_max_nodes: int = 400,
    ) -> None:
        self._client = client
        self._bundle_id = bundle_id
        self._ax_max_nodes = ax_max_nodes
        self._last_screen: tuple[int, int] = (0, 0)

    def screen_size(self) -> tuple[int, int]:
        return self._last_screen

    def screenshot(self) -> ScreenshotRef:
        cap = self._client.capture_screen(
            bundle_id=self._bundle_id,
            all_displays=self._bundle_id is None,
            output_format="png",
        )
        self._last_screen = (cap.width, cap.height)
        return ScreenshotRef(path=cap.path, width=cap.width, height=cap.height)

    def accessibility_tree(self) -> str | None:
        if self._bundle_id is None:
            return None
        try:
            snap = self._client.snapshot_accessibility_tree(
                bundle_id=self._bundle_id,
                include_position=True,
                max_nodes=self._ax_max_nodes,
            )
        except Exception:
            return None
        return _render_ax_digest(snap)

    def click(self, x, y, button="left") -> ActionResult:
        self._client.inject_mouse_click(x=x, y=y, button=button)
        return ActionResult(ok=True)

    def double_click(self, x, y) -> ActionResult:
        self._client.inject_mouse_click(x=x, y=y, button="left", double_click=True)
        return ActionResult(ok=True)

    def move(self, x, y) -> ActionResult:
        self._client.inject_mouse_move(x=x, y=y)
        return ActionResult(ok=True)

    def drag(self, x1, y1, x2, y2) -> ActionResult:
        self._client.inject_mouse_drag(from_x=x1, from_y=y1, to_x=x2, to_y=y2)
        return ActionResult(ok=True)

    def scroll(self, x, y, dx, dy) -> ActionResult:
        self._client.inject_mouse_scroll(x=x, y=y, dx=dx, dy=dy)
        return ActionResult(ok=True)

    def type_text(self, text) -> ActionResult:
        self._client.inject_keystrokes(text=text, focus_bundle_id=self._bundle_id)
        return ActionResult(ok=True)

    def key(self, chord) -> ActionResult:
        self._client.inject_keystrokes(
            text="", open_chord=chord, focus_bundle_id=self._bundle_id
        )
        return ActionResult(ok=True)


def _render_ax_digest(snapshot, max_lines: int = 200) -> str:
    """Flatten an AX snapshot into compact 'role · title @ x,y w×h' lines."""
    lines: list[str] = []

    def walk(node, depth: int) -> None:
        if len(lines) >= max_lines or node is None:
            return
        role = getattr(node, "role", "") or ""
        title = getattr(node, "title", "") or getattr(node, "value", "") or ""
        frame = getattr(node, "frame", None)
        if frame is not None:
            loc = f" @ {int(frame.x)},{int(frame.y)} {int(frame.width)}x{int(frame.height)}"
        else:
            loc = ""
        lines.append(f"{'  ' * depth}{role} · {title}{loc}".rstrip())
        for child in getattr(node, "children", []) or []:
            walk(child, depth + 1)

    walk(getattr(snapshot, "root", None), 0)
    return "\n".join(lines)
```

> NOTE: the AX node field names (`role`, `title`, `value`, `frame.x/y/width/height`, `children`) must match the generated `AXNode` message. Read `proto/mac_agent.proto`'s `AXNode` and adjust `_render_ax_digest` accessors to the real field names.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/computer_use/test_mac_executor.py -q`
Expected: PASS (4 passed).

- [ ] **Step 5: Commit**

```bash
git add chimera/computer_use/mac_executor.py tests/computer_use/test_mac_executor.py
git commit -m "feat(computer-use): MacComputerExecutor over MacAgentClient"
```

---

### Task 11: ClaudeBrain (tool-output translation; live call integration-gated)

**Files:**
- Create: `chimera/computer_use/claude_brain.py`
- Modify: `pyproject.toml` (optional `computer-use` extra: `anthropic`)
- Test: `tests/computer_use/test_claude_brain.py`

- [ ] **Step 1: Write the failing test (pure translation — no network)**

Create `tests/computer_use/test_claude_brain.py`:

```python
from chimera.computer_use.claude_brain import translate_tool_use
from chimera.computer_use.models import ActionType


def test_translate_left_click():
    a = translate_tool_use("computer", {"action": "left_click", "coordinate": [10, 20]})
    assert a.type is ActionType.CLICK and a.x == 10 and a.y == 20 and a.button == "left"


def test_translate_type_and_key():
    assert translate_tool_use("computer", {"action": "type", "text": "hi"}).text == "hi"
    assert translate_tool_use("computer", {"action": "key", "text": "cmd+a"}).chord == "cmd+a"


def test_translate_scroll_down_is_negative_dy():
    a = translate_tool_use(
        "computer",
        {"action": "scroll", "coordinate": [5, 6], "scroll_direction": "down", "scroll_amount": 3},
    )
    assert a.type is ActionType.SCROLL and a.dy == -3


def test_translate_left_click_drag():
    a = translate_tool_use(
        "computer",
        {"action": "left_click_drag", "start_coordinate": [1, 2], "coordinate": [3, 4]},
    )
    assert a.type is ActionType.DRAG and (a.x, a.y, a.to_x, a.to_y) == (1, 2, 3, 4)


def test_translate_unknown_raises():
    import pytest

    with pytest.raises(ValueError):
        translate_tool_use("computer", {"action": "teleport"})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/computer_use/test_claude_brain.py -q`
Expected: FAIL — `ModuleNotFoundError: chimera.computer_use.claude_brain`.

- [ ] **Step 3: Write the brain + translator**

Create `chimera/computer_use/claude_brain.py`:

```python
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from chimera.computer_use.models import Action, ActionType, Observation, TrajectoryStep

_SCROLL_DELTAS = {
    "up": (0, 1),
    "down": (0, -1),
    "left": (-1, 0),
    "right": (1, 0),
}


def translate_tool_use(name: str, inp: dict[str, Any]) -> Action:
    """Translate an Anthropic computer-tool `tool_use.input` into a CHIMERA Action."""
    action = inp.get("action")
    coord = inp.get("coordinate")

    if action in ("left_click", "right_click", "middle_click"):
        x, y = coord
        button = {"left_click": "left", "right_click": "right", "middle_click": "middle"}[action]
        return Action(type=ActionType.CLICK, x=x, y=y, button=button)
    if action == "double_click":
        x, y = coord
        return Action(type=ActionType.DOUBLE_CLICK, x=x, y=y)
    if action in ("mouse_move", "cursor_position"):
        x, y = coord
        return Action(type=ActionType.MOVE, x=x, y=y)
    if action == "left_click_drag":
        sx, sy = inp["start_coordinate"]
        x, y = coord
        return Action(type=ActionType.DRAG, x=sx, y=sy, to_x=x, to_y=y)
    if action == "scroll":
        x, y = coord
        amount = int(inp.get("scroll_amount", 3))
        ux, uy = _SCROLL_DELTAS[inp["scroll_direction"]]
        return Action(type=ActionType.SCROLL, x=x, y=y, dx=ux * amount, dy=uy * amount)
    if action == "type":
        return Action(type=ActionType.TYPE, text=inp["text"])
    if action == "key":
        return Action(type=ActionType.KEY, chord=inp["text"])
    if action == "wait":
        return Action(type=ActionType.WAIT, seconds=float(inp.get("duration", 1.0)))
    if action == "screenshot":
        # No-op act: the loop re-observes every step anyway.
        return Action(type=ActionType.WAIT, seconds=0.0)
    raise ValueError(f"unsupported computer-tool action: {action!r}")


class ClaudeBrain:
    """Vision-model policy using Anthropic's trained computer-use tool.

    The live API call is constructed here but exercised only in integration
    (skipif no ANTHROPIC_API_KEY). The load-bearing, unit-tested logic is
    `translate_tool_use`.
    """

    def __init__(self, *, model: str = "claude-opus-4-8", client: Any | None = None) -> None:
        self._model = model
        self._client = client  # injected anthropic client; lazily created if None

    def decide(
        self, goal: str, observation: Observation, history: Sequence[TrajectoryStep]
    ) -> Action:
        client = self._client or self._default_client()
        message = client.messages.create(
            model=self._model,
            max_tokens=1024,
            tools=[
                {
                    "type": "computer_20250124",
                    "name": "computer",
                    "display_width_px": observation.screen_width,
                    "display_height_px": observation.screen_height,
                    "display_number": 1,
                }
            ],
            betas=["computer-use-2025-01-24"],
            messages=self._build_messages(goal, observation),
        )
        for block in message.content:
            if getattr(block, "type", None) == "tool_use" and block.name == "computer":
                return translate_tool_use(block.name, dict(block.input))
        # No tool call => model considers the task complete.
        text = "".join(getattr(b, "text", "") for b in message.content)
        return Action(type=ActionType.DONE, summary=text or "task complete")

    def _build_messages(self, goal: str, observation: Observation) -> list[dict[str, Any]]:
        import base64

        with open(observation.screenshot.path, "rb") as fh:
            b64 = base64.standard_b64encode(fh.read()).decode()
        grounding = f"\n\nAccessibility tree:\n{observation.ax_digest}" if observation.ax_digest else ""
        return [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": f"Goal: {goal}{grounding}"},
                    {
                        "type": "image",
                        "source": {"type": "base64", "media_type": "image/png", "data": b64},
                    },
                ],
            }
        ]

    def _default_client(self):
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover - import guard
            raise RuntimeError(
                "ClaudeBrain needs the 'anthropic' package "
                "(install the 'computer-use' extra)"
            ) from exc
        return anthropic.Anthropic()
```

- [ ] **Step 4: Add the optional dependency extra**

In `pyproject.toml` under `[project.optional-dependencies]`, add:

```toml
computer-use = ["anthropic>=0.40"]
```

- [ ] **Step 5: Run test to verify it passes**

Run: `pytest tests/computer_use/test_claude_brain.py -q`
Expected: PASS (5 passed).

- [ ] **Step 6: Commit**

```bash
git add chimera/computer_use/claude_brain.py pyproject.toml tests/computer_use/test_claude_brain.py
git commit -m "feat(computer-use): ClaudeBrain + computer-tool action translation"
```

---

### Task 12: Wire real executor/brain construction into the adapter

**Files:**
- Modify: `chimera/adapters/computer_use.py`
- Test: `tests/computer_use/test_adapter_wiring.py`

- [ ] **Step 1: Write the failing test**

Create `tests/computer_use/test_adapter_wiring.py`:

```python
import sys
import uuid

import pytest

from chimera.adapters.computer_use import ComputerUseAdapter
from chimera.core.models import AccessLevel, Target


def _target(params):
    return Target(
        id=uuid.uuid4(),
        kind="desktop-app",
        adapter="computer-use",
        params=params,
        access_level=AccessLevel.BLACK_BOX,
        local=True,
    )


@pytest.mark.skipif(sys.platform != "darwin", reason="Mac executor needs Darwin")
def test_prepare_builds_mac_executor_from_params(monkeypatch):
    built = {}

    class FakeClient:
        @classmethod
        def connect_or_autostart(cls, **kw):
            built["client"] = True
            return cls()

    monkeypatch.setattr("chimera.adapters.computer_use.MacAgentClient", FakeClient)
    adapter = ComputerUseAdapter()  # no injected executor/brain
    adapter.prepare(_target({"executor": "mac", "bundle_id": "com.apple.TextEdit"}), authorization_ok=True)
    assert built.get("client") is True


def test_injected_executor_and_brain_skip_construction():
    from tests.computer_use.mocks import MockComputerExecutor

    class B:
        def decide(self, goal, observation, history):
            from chimera.computer_use.models import Action, ActionType

            return Action(type=ActionType.DONE)

    adapter = ComputerUseAdapter(executor=MockComputerExecutor(), brain=B())
    adapter.prepare(_target({}), authorization_ok=True)  # must not raise
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/computer_use/test_adapter_wiring.py -q`
Expected: `test_injected_executor_and_brain_skip_construction` fails — `prepare` currently raises `ValueError` when no executor is injected even though one is, OR the mac construction branch doesn't exist.

- [ ] **Step 3: Implement construction in `prepare`**

In `chimera/adapters/computer_use.py`, replace the `prepare` body's `raise ValueError(...)` branch with construction from params:

```python
    def prepare(self, target: Target, authorization_ok: bool) -> None:
        if not target.local and not authorization_ok:
            raise PermissionError(
                "computer-use adapter requires authorization for non-local targets"
            )
        if self._executor is None:
            self._executor = self._build_executor(target.params)
        if self._brain is None:
            self._brain = self._build_brain(target.params)

    def _build_executor(self, params: dict[str, Any]):
        kind = params.get("executor", "mac")
        if kind == "mac":
            from chimera.computer_use.mac_executor import MacComputerExecutor

            client = MacAgentClient.connect_or_autostart()
            self._owned_client = client
            return MacComputerExecutor(client=client, bundle_id=params.get("bundle_id"))
        raise ValueError(f"unsupported executor kind: {kind!r} (Phase-1 supports 'mac')")

    def _build_brain(self, params: dict[str, Any]):
        from chimera.computer_use.claude_brain import ClaudeBrain

        return ClaudeBrain(model=params.get("model", "claude-opus-4-8"))
```

Add the imports at the top of the file:

```python
from chimera.ipc.mac_agent_client import MacAgentClient
```

And initialize `self._owned_client = None` in `__init__`; in `teardown()`, before the temp-dir cleanup, add:

```python
        client = getattr(self, "_owned_client", None)
        self._owned_client = None
        if client is not None:
            client.close()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/computer_use/test_adapter_wiring.py -q`
Expected: PASS (the Darwin test is skipped on Linux CI; the injected-executor test passes everywhere).

- [ ] **Step 5: Run the full computer-use suite**

Run: `pytest tests/computer_use tests/integration/test_mac_agent_inject_mouse.py -q`
Expected: all pass (Darwin-only paths skipped on CI).

- [ ] **Step 6: Commit**

```bash
git add chimera/adapters/computer_use.py tests/computer_use/test_adapter_wiring.py
git commit -m "feat(computer-use): construct Mac executor + Claude brain from target params"
```

---

### Task 13: README + capability docs

**Files:**
- Create: `chimera/computer_use/README.md`
- Modify: `docs/DESIGN.md` (implementation-status note for computer-use)

- [ ] **Step 1: Write the module README**

Create `chimera/computer_use/README.md` documenting: the perceive→think→act loop, the `ComputerExecutor`/`Brain` protocols, how to configure the `computer-use` adapter target (`params: {executor: "mac", bundle_id: ..., model: ...}`), the dual-use warning, and trajectory record/replay usage. Include a runnable example pointing at a benign local app (e.g. TextEdit) under the scratch-gate.

- [ ] **Step 2: Update DESIGN.md status**

In `docs/DESIGN.md`, update the implementation-status note: the agentic computer-use subsystem (Approach A) Phase-1 (macOS) is now implemented — `ComputerExecutor`/`Brain`/`AgenticLoop`/trajectory + `computer-use` adapter + `InjectMouse` RPC; Linux/Windows/Web executors remain deferred.

- [ ] **Step 3: Commit**

```bash
git add chimera/computer_use/README.md docs/DESIGN.md
git commit -m "docs(computer-use): module README + DESIGN status update"
```

---

## Final verification

- [ ] **Run the complete suite (CI-faithful core venv):**

Run: `pytest -q`
Expected: all pass or skip; zero failures. Darwin-only and `anthropic`-dependent paths skip cleanly on Linux/core install.

- [ ] **Confirm adapter is discoverable:**

Run: `python -c "from chimera.core.registry import default_registry; r=default_registry(); r.discover(); print('computer-use registered')"`
Expected: prints the line without error.

- [ ] **Manual on-device smoke test (macOS, optional, gated):** with `CHIMERA_USE_REAL_PATHS` unset (scratch-gate active), run a benign goal against TextEdit and confirm a trajectory is recorded and replayable.

---

## Notes for the implementer

- **TraceBuilder API:** Tasks 5 reference `add_span`/`add_artifact`. Verify the exact method names/signatures in `chimera/core/protocols.py:158-209` before writing and adapt the calls — the behavior (one span per step, trajectory artifact attached) is what matters.
- **Registry accessors:** `get_adapter_class` / `list_adapters` names in Tasks 5–6 are illustrative; use the real accessors from `chimera/core/registry.py`.
- **Proto field names:** Swift type names (Task 8) and AX node field names (Task 10) must be copied from the regenerated stubs / `mac_agent.proto` — do not guess.
- **Frozen models:** every new pydantic model uses `ConfigDict(frozen=True)`; build new trajectories via `with_step`/`finalize`, never mutation.
