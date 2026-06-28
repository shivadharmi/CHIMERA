from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from chimera.computer_use.models import Action, ActionType, Observation, TrajectoryStep

_SCROLL_UNIT = {
    "up": (0, 1),
    "down": (0, -1),
    "left": (-1, 0),
    "right": (1, 0),
}


def translate_tool_use(name: str, inp: dict[str, Any]) -> Action:
    """Translate an Anthropic computer-tool ``tool_use.input`` into a CHIMERA Action."""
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
        ux, uy = _SCROLL_UNIT[inp["scroll_direction"]]
        return Action(type=ActionType.SCROLL, x=x, y=y, dx=ux * amount, dy=uy * amount)
    if action == "type":
        return Action(type=ActionType.TYPE, text=inp["text"])
    if action == "key":
        return Action(type=ActionType.KEY, chord=inp["text"])
    if action == "wait":
        return Action(type=ActionType.WAIT, seconds=float(inp.get("duration", 1.0)))
    if action == "screenshot":
        return Action(type=ActionType.WAIT, seconds=0.0)
    raise ValueError(f"unsupported computer-tool action: {action!r}")


class ClaudeBrain:
    """Vision-model policy using Anthropic's trained computer-use tool.

    The live API call is constructed here but exercised only in integration
    (no unit test hits the network). The load-bearing, unit-tested logic is
    ``translate_tool_use``.
    """

    def __init__(self, *, model: str = "claude-opus-4-8", client: Any | None = None) -> None:
        self._model = model
        self._client = client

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
                "ClaudeBrain needs the 'anthropic' package (install the 'computer-use' extra)"
            ) from exc
        return anthropic.Anthropic()
