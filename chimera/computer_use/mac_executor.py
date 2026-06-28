"""MacComputerExecutor — ComputerExecutor backed by the chimera-mac-agent gRPC client.

The client is fully mocked in tests so this module runs on any OS.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from chimera.computer_use.executor import ActionDispatchMixin
from chimera.computer_use.models import ActionResult, ScreenshotRef
from chimera.core.cleanup import is_under_tmp_root
from chimera.ipc.mac_agent_client import MacAgentClient

_log = logging.getLogger(__name__)


class MacComputerExecutor(ActionDispatchMixin):
    """ComputerExecutor backed by the chimera-mac-agent over gRPC.

    Coordinates are logical points; the mac-agent handles scale conversion
    on the Swift side. ``bundle_id`` pins screen captures and keystroke
    focus to the target application. When ``bundle_id`` is ``None`` the
    executor captures all displays and skips accessibility-tree snapshots.
    """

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
        # Screenshot files the mac-agent wrote (under the OS temp dir); removed
        # by cleanup() so a long run doesn't leak PNGs on disk.
        self._screenshots: list[str] = []

    # ------------------------------------------------------------------
    # ComputerExecutor primitives
    # ------------------------------------------------------------------

    def screen_size(self) -> tuple[int, int]:
        """Return the dimensions from the most recent screenshot call."""
        return self._last_screen

    def screenshot(self) -> ScreenshotRef:
        """Capture the screen (or the target app window) and return a ref.

        Uses ``bundle_id`` scoped capture when available; falls back to
        all-displays when no bundle is set. Updates the cached screen size
        for subsequent ``screen_size()`` calls.
        """
        if self._bundle_id is not None:
            cap = self._client.capture_screen(
                bundle_id=self._bundle_id,
                output_format="png",
            )
        else:
            cap = self._client.capture_screen(
                all_displays=True,
                output_format="png",
            )
        self._last_screen = (cap.width_px, cap.height_px)
        self._screenshots.append(cap.path)
        return ScreenshotRef(path=cap.path, width=cap.width_px, height=cap.height_px)

    def accessibility_tree(self) -> str | None:
        """Return a compact text digest of the app's AX tree, or ``None``.

        Returns ``None`` when no ``bundle_id`` is set (we don't know which
        app to snapshot). Any RPC error is silently swallowed and also
        returns ``None`` so the agent can continue with screenshot-only
        observation.
        """
        if self._bundle_id is None:
            return None
        try:
            snap = self._client.snapshot_accessibility_tree(
                bundle_id=self._bundle_id,
                include_position=True,
                max_nodes=self._ax_max_nodes,
            )
        except Exception:
            # Graceful degradation: continue with screenshot-only observation,
            # but log so a real RPC/TCC misconfiguration is diagnosable.
            _log.debug("AX snapshot failed for %s; continuing screenshot-only",
                       self._bundle_id, exc_info=True)
            return None
        return _render_ax_digest(snap)

    def click(self, x: int, y: int, button: str = "left") -> ActionResult:
        self._client.inject_mouse_click(x=x, y=y, button=button)
        return ActionResult(ok=True)

    def double_click(self, x: int, y: int) -> ActionResult:
        self._client.inject_mouse_click(x=x, y=y, button="left", double_click=True)
        return ActionResult(ok=True)

    def move(self, x: int, y: int) -> ActionResult:
        self._client.inject_mouse_move(x=x, y=y)
        return ActionResult(ok=True)

    def drag(self, x1: int, y1: int, x2: int, y2: int) -> ActionResult:
        self._client.inject_mouse_drag(from_x=x1, from_y=y1, to_x=x2, to_y=y2)
        return ActionResult(ok=True)

    def scroll(self, x: int, y: int, dx: int, dy: int) -> ActionResult:
        self._client.inject_mouse_scroll(x=x, y=y, dx=dx, dy=dy)
        return ActionResult(ok=True)

    def type_text(self, text: str) -> ActionResult:
        """Type arbitrary text into the focused app.

        ``inject_keystrokes`` signature:
            inject_keystrokes(text, *, submit, submit_with_command,
                              open_chord, post_chord_delay_seconds,
                              focus_bundle_id, timeout)

        ``open_chord`` is a human-readable chord string (e.g. ``"cmd+i"``)
        that is sent *before* the text. We don't use it here — typing
        plain text needs no chord prefix. ``focus_bundle_id`` ensures the
        target app is in the foreground before keystrokes fire.
        """
        self._client.inject_keystrokes(text, focus_bundle_id=self._bundle_id)
        return ActionResult(ok=True)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def cleanup(self) -> None:
        """Remove screenshot files captured during the run.

        Only deletes paths under a system temp root (never a real ``$HOME``
        path the agent might unexpectedly return). Safe to call repeatedly.
        The adapter calls this from ``teardown`` unless ``CHIMERA_KEEP_ARTIFACTS``
        is set.
        """
        for path in self._screenshots:
            p = Path(path)
            try:
                if p.exists() and is_under_tmp_root(p):
                    os.remove(p)
            except OSError:
                _log.debug("could not remove screenshot %s", path, exc_info=True)
        self._screenshots = []

    def key(self, chord: str) -> ActionResult:
        """Send a keyboard chord (e.g. ``"cmd+shift+l"``) without typing text.

        ``inject_keystrokes`` accepts ``open_chord`` as a string in
        ``"modifier+key"`` notation and parses it internally via
        ``_parse_chord``. We pass an empty ``text`` string so only the
        chord fires. ``focus_bundle_id`` brings the target app forward
        first.
        """
        self._client.inject_keystrokes(
            "",
            open_chord=chord,
            focus_bundle_id=self._bundle_id,
        )
        return ActionResult(ok=True)


# ---------------------------------------------------------------------------
# AX digest renderer
# ---------------------------------------------------------------------------


def _render_ax_digest(snapshot: object, max_lines: int = 200) -> str:
    """Flatten an AX snapshot into compact ``role · title @ x,y w×h`` lines.

    Each line is indented by depth, making the tree structure readable
    at a glance without requiring full XML/JSON.
    """
    lines: list[str] = []

    def walk(node: object, depth: int) -> None:
        if len(lines) >= max_lines or node is None:
            return
        role = getattr(node, "role", "") or ""
        title = getattr(node, "title", "") or getattr(node, "value", "") or ""
        frame = getattr(node, "frame", None)
        loc = ""
        if frame is not None:
            loc = (
                f" @ {int(frame.x)},{int(frame.y)}"
                f" {int(frame.width)}x{int(frame.height)}"
            )
        lines.append(f"{'  ' * depth}{role} · {title}{loc}".rstrip())
        for child in getattr(node, "children", []) or []:
            walk(child, depth + 1)

    walk(getattr(snapshot, "root", None), 0)
    return "\n".join(lines)
