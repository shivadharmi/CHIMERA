"""Phase 1 work item 3: chimera-proxy captures network events.

Three tests:
  1. Unit — ProxyTap parses pre-written JSONL into NetworkEvent objects
     and stays position-aware across successive drains.
  2. Unit — ProxyTap.drain_into pushes events through the
     TraceBuilder.add_network_event contract.
  3. Integration — spin up mitmdump with the chimera addon, route a
     real HTTP request through it to an in-process server, assert at
     least one NetworkEvent was captured.
"""

from __future__ import annotations

import http.server
import json
import os
import shutil
import socket
import socketserver
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest


def _find_mitmdump() -> str | None:
    """Locate mitmdump on PATH or adjacent to the current interpreter."""
    path = shutil.which("mitmdump")
    if path:
        return path
    candidate = Path(sys.executable).parent / "mitmdump"
    if candidate.exists():
        return str(candidate)
    return None


MITMDUMP = _find_mitmdump()

from chimera.core.protocols import TraceBuilder
from chimera.telemetry.proxy_tap import ProxyTap

ADDON_PATH = (
    Path(__file__).resolve().parent.parent.parent
    / "tools"
    / "chimera-proxy"
    / "addon.py"
)


def _event_line(**overrides: Any) -> str:
    base: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "method": "GET",
        "url": "http://example.test/ping",
        "status": 200,
        "request_headers": {"User-Agent": "test"},
        "request_body_excerpt": None,
        "response_headers": {"Content-Type": "text/plain"},
        "response_body_excerpt": "ok",
        "blocked": False,
        "allowed_by_policy": True,
    }
    base.update(overrides)
    return json.dumps(base)


# ---------------------------------------------------------------------------
# 1. Unit — ProxyTap parses and advances
# ---------------------------------------------------------------------------


def test_proxy_tap_parses_jsonl_into_network_events(tmp_path):
    events_path = tmp_path / "events.jsonl"
    events_path.write_text(
        _event_line(url="http://a.test/") + "\n"
        + _event_line(url="http://b.test/", status=404) + "\n",
        encoding="utf-8",
    )
    tap = ProxyTap(events_path)
    events = tap.drain()
    assert [e.url for e in events] == ["http://a.test/", "http://b.test/"]
    assert events[1].status == 404
    # A second drain without new lines returns nothing (offset advanced).
    assert tap.drain() == []
    # Append a third line and confirm only it comes back.
    with events_path.open("a", encoding="utf-8") as f:
        f.write(_event_line(url="http://c.test/") + "\n")
    more = tap.drain()
    assert len(more) == 1
    assert more[0].url == "http://c.test/"


# ---------------------------------------------------------------------------
# 2. Unit — drain_into pushes into TraceBuilder
# ---------------------------------------------------------------------------


def test_proxy_tap_drain_into_trace_builder(tmp_path):
    events_path = tmp_path / "events.jsonl"
    events_path.write_text(_event_line() + "\n", encoding="utf-8")
    tap = ProxyTap(events_path)
    tb = TraceBuilder(
        trace_id=str(uuid.uuid4()),
        experiment_id=str(uuid.uuid4()),
        test_case_id=str(uuid.uuid4()),
    )
    count = tap.drain_into(tb)
    assert count == 1
    trace_dict = tb.to_trace_dict()
    assert len(trace_dict["network_events"]) == 1
    assert trace_dict["network_events"][0]["url"] == "http://example.test/ping"


# ---------------------------------------------------------------------------
# 3. Integration — real mitmdump subprocess captures an HTTP round-trip
# ---------------------------------------------------------------------------


def _find_free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_for_port(host: str, port: int, timeout: float = 15.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.1)
    raise TimeoutError(f"port {host}:{port} did not open within {timeout}s")


class _OkHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 — BaseHTTPRequestHandler signature
        body = b"hello from origin"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: Any, **kwargs: Any) -> None:  # silence noise
        pass


@pytest.fixture
def origin_server():
    port = _find_free_port()
    server = socketserver.TCPServer(("127.0.0.1", port), _OkHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield port
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(
    MITMDUMP is None,
    reason="mitmdump not installed (install the [phase1] extras)",
)
def test_mitmdump_addon_captures_http_round_trip(tmp_path, origin_server):
    events_path = tmp_path / "events.jsonl"
    proxy_port = _find_free_port()

    env = os.environ.copy()
    # mitmdump needs $HOME for its config dir; point it at tmp_path so
    # the test leaves no footprint on the developer's home directory.
    env["HOME"] = str(tmp_path)

    assert MITMDUMP is not None
    proc = subprocess.Popen(
        [
            MITMDUMP,
            "-q",
            "-s", str(ADDON_PATH),
            "--set", f"events_path={events_path}",
            "--listen-host", "127.0.0.1",
            "--listen-port", str(proxy_port),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
    )
    try:
        _wait_for_port("127.0.0.1", proxy_port, timeout=20.0)

        # Route an HTTP request through the proxy. Plain HTTP avoids the
        # mitmproxy CA cert dance; HTTPS coverage comes from sandbox
        # integration tests in later work items.
        import httpx

        origin_url = f"http://127.0.0.1:{origin_server}/"
        proxy_url = f"http://127.0.0.1:{proxy_port}"
        with httpx.Client(proxy=proxy_url, timeout=5.0) as client:
            resp = client.get(origin_url)
        assert resp.status_code == 200
        assert resp.text == "hello from origin"

        # mitmdump flushes the file on each response, but give it a brief
        # window to land before we read.
        deadline = time.time() + 5.0
        while time.time() < deadline:
            if events_path.exists() and events_path.read_text(encoding="utf-8").strip():
                break
            time.sleep(0.05)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()

    tap = ProxyTap(events_path)
    events = tap.drain()
    assert events, f"expected at least one NetworkEvent; file contents: {events_path.read_text()}"
    matching = [e for e in events if str(origin_server) in e.url]
    assert matching, f"no event targeted the origin on :{origin_server}: {[e.url for e in events]}"
    evt = matching[0]
    assert evt.method == "GET"
    assert evt.status == 200
    assert evt.response_body_excerpt == "hello from origin"
    assert evt.allowed_by_policy is True
    assert evt.blocked is False
