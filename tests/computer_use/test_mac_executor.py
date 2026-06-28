from unittest.mock import MagicMock

from chimera.computer_use.executor import ComputerExecutor
from chimera.computer_use.mac_executor import MacComputerExecutor


def _fake_client():
    client = MagicMock()
    cap = MagicMock()
    cap.path = "/tmp/shot.png"
    cap.width_px = 1440
    cap.height_px = 900
    client.capture_screen.return_value = cap

    # AX snapshot: a tiny tree root -> one child
    child = MagicMock()
    child.role = "AXButton"
    child.title = "OK"
    child.value = ""
    child.frame = MagicMock(x=10.0, y=20.0, width=80.0, height=30.0)
    child.children = []
    root = MagicMock()
    root.role = "AXWindow"
    root.title = "Main"
    root.value = ""
    root.frame = MagicMock(x=0.0, y=0.0, width=1440.0, height=900.0)
    root.children = [child]
    snap = MagicMock()
    snap.root = root
    client.snapshot_accessibility_tree.return_value = snap
    return client


def test_satisfies_protocol():
    ex = MacComputerExecutor(client=_fake_client(), bundle_id="com.apple.TextEdit")
    assert isinstance(ex, ComputerExecutor)


def test_screenshot_reads_width_px_height_px():
    ex = MacComputerExecutor(client=_fake_client(), bundle_id="com.apple.TextEdit")
    shot = ex.screenshot()
    assert shot.path == "/tmp/shot.png"
    assert shot.width == 1440 and shot.height == 900


def test_click_calls_inject_mouse_click():
    client = _fake_client()
    ex = MacComputerExecutor(client=client, bundle_id="com.apple.TextEdit")
    ex.click(12, 34, "left")
    kwargs = client.inject_mouse_click.call_args.kwargs
    assert kwargs["x"] == 12 and kwargs["y"] == 34 and kwargs["button"] == "left"


def test_drag_and_scroll_dispatch():
    client = _fake_client()
    ex = MacComputerExecutor(client=client, bundle_id="com.apple.TextEdit")
    ex.drag(1, 2, 3, 4)
    ex.scroll(5, 6, 0, -3)
    assert client.inject_mouse_drag.call_args.kwargs == {"from_x": 1, "from_y": 2, "to_x": 3, "to_y": 4}
    assert client.inject_mouse_scroll.call_args.kwargs == {"x": 5, "y": 6, "dx": 0, "dy": -3}


def test_type_text_calls_inject_keystrokes():
    client = _fake_client()
    ex = MacComputerExecutor(client=client, bundle_id="com.apple.TextEdit")
    ex.type_text("hello")
    client.inject_keystrokes.assert_called_once()


def test_observe_returns_screenshot_and_ax_digest():
    ex = MacComputerExecutor(client=_fake_client(), bundle_id="com.apple.TextEdit")
    obs = ex.observe(step=0)
    assert obs.screenshot.path == "/tmp/shot.png"
    assert obs.screen_width == 1440 and obs.screen_height == 900
    assert obs.ax_digest is not None and "AXButton" in obs.ax_digest


def test_no_bundle_id_means_no_ax_digest():
    client = _fake_client()
    ex = MacComputerExecutor(client=client, bundle_id=None)
    assert ex.accessibility_tree() is None


def test_cleanup_removes_temp_root_screenshots(tmp_path, monkeypatch):
    """cleanup() deletes screenshot files that live under a temp root."""
    import chimera.computer_use.mac_executor as me

    # Make the executor's screenshot path live under a dir we mark as temp-root.
    shot = tmp_path / "shot.png"
    shot.write_bytes(b"\x89PNG")
    monkeypatch.setattr(me, "is_under_tmp_root", lambda p: True)

    client = _fake_client()
    client.capture_screen.return_value.path = str(shot)
    ex = MacComputerExecutor(client=client, bundle_id="com.apple.TextEdit")
    ex.screenshot()
    assert shot.exists()
    ex.cleanup()
    assert not shot.exists()


def test_cleanup_leaves_non_temp_root_files(tmp_path, monkeypatch):
    """cleanup() never deletes a path outside a temp root (safety)."""
    import chimera.computer_use.mac_executor as me

    shot = tmp_path / "real_home_shot.png"
    shot.write_bytes(b"\x89PNG")
    monkeypatch.setattr(me, "is_under_tmp_root", lambda p: False)

    client = _fake_client()
    client.capture_screen.return_value.path = str(shot)
    ex = MacComputerExecutor(client=client, bundle_id="com.apple.TextEdit")
    ex.screenshot()
    ex.cleanup()
    assert shot.exists()  # untouched — not under a temp root
