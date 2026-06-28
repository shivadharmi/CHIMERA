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
