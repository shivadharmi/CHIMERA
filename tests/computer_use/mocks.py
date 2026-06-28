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
