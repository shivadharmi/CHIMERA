import pytest

from chimera.computer_use.claude_brain import translate_tool_use
from chimera.computer_use.models import ActionType


def test_translate_left_click():
    a = translate_tool_use("computer", {"action": "left_click", "coordinate": [10, 20]})
    assert a.type is ActionType.CLICK and a.x == 10 and a.y == 20 and a.button == "left"


def test_translate_right_and_middle_click():
    assert translate_tool_use("computer", {"action": "right_click", "coordinate": [1, 2]}).button == "right"
    assert translate_tool_use("computer", {"action": "middle_click", "coordinate": [1, 2]}).button == "middle"


def test_translate_double_click():
    a = translate_tool_use("computer", {"action": "double_click", "coordinate": [3, 4]})
    assert a.type is ActionType.DOUBLE_CLICK and a.x == 3 and a.y == 4


def test_translate_type_and_key():
    assert translate_tool_use("computer", {"action": "type", "text": "hi"}).text == "hi"
    k = translate_tool_use("computer", {"action": "key", "text": "cmd+a"})
    assert k.type is ActionType.KEY and k.chord == "cmd+a"


def test_translate_scroll_directions():
    down = translate_tool_use("computer", {"action": "scroll", "coordinate": [5, 6], "scroll_direction": "down", "scroll_amount": 3})
    assert down.type is ActionType.SCROLL and down.dy == -3 and down.dx == 0
    up = translate_tool_use("computer", {"action": "scroll", "coordinate": [5, 6], "scroll_direction": "up", "scroll_amount": 2})
    assert up.dy == 2
    right = translate_tool_use("computer", {"action": "scroll", "coordinate": [5, 6], "scroll_direction": "right", "scroll_amount": 4})
    assert right.dx == 4 and right.dy == 0


def test_translate_left_click_drag():
    a = translate_tool_use("computer", {"action": "left_click_drag", "start_coordinate": [1, 2], "coordinate": [3, 4]})
    assert a.type is ActionType.DRAG and (a.x, a.y, a.to_x, a.to_y) == (1, 2, 3, 4)


def test_translate_wait_and_screenshot():
    assert translate_tool_use("computer", {"action": "wait", "duration": 2}).type is ActionType.WAIT
    # screenshot maps to a no-op WAIT(0) — the loop re-observes every step anyway
    assert translate_tool_use("computer", {"action": "screenshot"}).type is ActionType.WAIT


def test_translate_unknown_raises():
    with pytest.raises(ValueError):
        translate_tool_use("computer", {"action": "teleport"})
