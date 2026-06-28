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
