"""Integration tests for inject_mouse_* wrapper methods on MacAgentClient.

These tests exercise the four wrappers (click, move, drag, scroll) by
mocking _stub so no real mac-agent process is needed.  They verify:
  - the correct InjectMouseRequest oneof variant is built from the
    keyword arguments, and
  - the auth metadata header is stamped on every call.

_metadata() reads self.token (a dataclass field), so we set it in
_client_with_mock_stub() before calling any method.
"""

from unittest.mock import MagicMock

from chimera.ipc._generated import mac_agent_pb2
from chimera.ipc.mac_agent_client import MacAgentClient


def _client_with_mock_stub() -> MacAgentClient:
    """Build a MacAgentClient that bypasses __init__ / connect.

    MacAgentClient is a dataclass; __new__ skips __init__ so we must
    set the minimal attributes ourselves:
      - token   → read by _metadata() to form the auth header
      - _stub   → the gRPC stub; replaced with a MagicMock here
    """
    client = MacAgentClient.__new__(MacAgentClient)
    # _metadata() returns [("authorization", f"bearer {self.token}")]
    client.token = "test-token-abc123"
    client._stub = MagicMock()
    client._stub.InjectMouse.return_value = mac_agent_pb2.InjectMouseResponse(
        success=True
    )
    return client


def test_inject_mouse_click_builds_click_op_and_stamps_auth(monkeypatch):
    client = _client_with_mock_stub()
    resp = client.inject_mouse_click(x=10, y=20, button="left")
    assert resp.success
    sent = client._stub.InjectMouse.call_args.args[0]
    assert sent.click.x == 10 and sent.click.y == 20 and sent.click.button == "left"
    # auth metadata stamped
    md = client._stub.InjectMouse.call_args.kwargs["metadata"]
    assert any("authorization" == k for k, _ in md)


def test_inject_mouse_click_double(monkeypatch):
    client = _client_with_mock_stub()
    client.inject_mouse_click(x=1, y=2, double_click=True)
    sent = client._stub.InjectMouse.call_args.args[0]
    assert sent.click.double_click is True


def test_inject_mouse_move(monkeypatch):
    client = _client_with_mock_stub()
    client.inject_mouse_move(x=5, y=6)
    sent = client._stub.InjectMouse.call_args.args[0]
    assert sent.move.x == 5 and sent.move.y == 6


def test_inject_mouse_drag(monkeypatch):
    client = _client_with_mock_stub()
    client.inject_mouse_drag(from_x=1, from_y=2, to_x=3, to_y=4)
    sent = client._stub.InjectMouse.call_args.args[0]
    assert (sent.drag.from_x, sent.drag.from_y, sent.drag.to_x, sent.drag.to_y) == (
        1,
        2,
        3,
        4,
    )


def test_inject_mouse_scroll(monkeypatch):
    client = _client_with_mock_stub()
    client.inject_mouse_scroll(x=1, y=2, dx=0, dy=-3)
    sent = client._stub.InjectMouse.call_args.args[0]
    assert sent.scroll.dy == -3
