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
