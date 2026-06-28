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
