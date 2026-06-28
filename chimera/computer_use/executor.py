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
