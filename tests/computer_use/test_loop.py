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


def test_loop_sleeps_on_wait_action():
    """A WAIT action with seconds must call the injected sleeper."""
    ex = MockComputerExecutor()
    brain = ScriptedBrain(
        [Action(type=ActionType.WAIT, seconds=2.5), Action(type=ActionType.DONE)]
    )
    slept: list[float] = []
    loop = AgenticLoop(executor=ex, brain=brain, max_steps=10, sleeper=slept.append)
    loop.run(goal="wait then finish")
    assert slept == [2.5]


def test_loop_does_not_sleep_without_wait():
    ex = MockComputerExecutor()
    brain = ScriptedBrain([Action(type=ActionType.CLICK, x=0, y=0), Action(type=ActionType.DONE)])
    slept: list[float] = []
    loop = AgenticLoop(executor=ex, brain=brain, max_steps=10, sleeper=slept.append)
    loop.run(goal="g")
    assert slept == []


def test_loop_error_outcome_when_brain_raises():
    """A brain that raises ends the run with ERROR, not a crash."""
    ex = MockComputerExecutor()

    class BoomBrain:
        def decide(self, goal, observation, history):
            raise RuntimeError("brain exploded")

    loop = AgenticLoop(executor=ex, brain=BoomBrain(), max_steps=10)
    traj = loop.run(goal="g")
    assert traj.outcome is Outcome.ERROR
    assert len(traj.steps) == 0  # nothing applied


def test_loop_error_outcome_when_executor_apply_raises():
    """An executor primitive that raises is recorded as a failed step + ERROR."""

    class BoomExecutor(MockComputerExecutor):
        def click(self, x, y, button="left"):
            raise RuntimeError("rpc down")

    ex = BoomExecutor()
    brain = ScriptedBrain([Action(type=ActionType.CLICK, x=1, y=1)])
    loop = AgenticLoop(executor=ex, brain=brain, max_steps=10)
    traj = loop.run(goal="g")
    assert traj.outcome is Outcome.ERROR
    assert len(traj.steps) == 1
    assert traj.steps[0].result.ok is False
    assert "rpc down" in traj.steps[0].result.error
