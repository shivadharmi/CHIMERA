"""WebSocket relay + client for ``chimera-browser-ext`` (Phase 3 WI10/11).

The MV3 service worker connects *to us*: it opens a WebSocket to
``ws://127.0.0.1:<port>/relay`` with the bearer token in the first
``hello`` frame. We then speak JSON-RPC against it, one request per
proto method from ``proto/browser_ext.proto``. Console events are
pushed asynchronously as ``{"event":"ConsoleMessage", ...}`` frames.

Usage (sync, from an adapter)::

    with BrowserExtRelay.autostart() as relay:
        relay.wait_for_extension(timeout=30)
        target = relay.attach(url_prefix="https://example.test")
        relay.navigate(target, "https://example.test/chat")
        relay.evaluate(target, "document.title")
        relay.query_selector(target, "textarea")

``BrowserExtRelay`` runs an anyio event loop on a background thread
and exposes *synchronous* methods so callers match the existing
adapter protocol (which is sync today). The loop is torn down on
``close()`` / context-manager exit.
"""

from __future__ import annotations

import json
import secrets
import socket
import threading
import uuid
from concurrent.futures import Future
from dataclasses import dataclass, field
from queue import Queue, Empty
from typing import Any, Callable

import anyio
import websockets
from websockets.asyncio.server import ServerConnection, serve

__all__ = [
    "AttachedBrowserTarget",
    "BrowserExtRelay",
    "BrowserExtRelayError",
]


class BrowserExtRelayError(RuntimeError):
    """Raised when the relay or extension is in an unexpected state."""


@dataclass
class AttachedBrowserTarget:
    target_id: str
    tab_id: int
    current_url: str


@dataclass
class _PendingRequest:
    future: Future


class BrowserExtRelay:
    """One-shot WebSocket server that accepts the extension and
    exposes a JSON-RPC client against its connection.

    Lifecycle:
      * Construct with ``autostart()`` — binds a free localhost port
        and returns immediately; the server runs on a background
        thread.
      * Call ``wait_for_extension()`` to block until an extension
        ``hello`` frame arrives with a matching token.
      * Use ``attach()`` / ``navigate()`` / etc. synchronously.
      * ``close()`` (or exit the ``with`` block) stops the server
        and joins the background thread.
    """

    def __init__(
        self,
        *,
        host: str = "127.0.0.1",
        port: int,
        token: str,
    ) -> None:
        self.host = host
        self.port = port
        self.token = token
        self._thread: threading.Thread | None = None
        self._shutdown_event: anyio.Event | None = None
        self._portal: anyio.from_thread.BlockingPortal | None = None
        self._connection: ServerConnection | None = None
        self._pending: dict[str, _PendingRequest] = {}
        self._pending_lock = threading.Lock()
        self._console_subscribers: list[Callable[[str, dict[str, Any]], None]] = []
        self._extension_ready = threading.Event()
        self._server_ready = threading.Event()
        self._server_start_error: BaseException | None = None

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    @classmethod
    def autostart(
        cls,
        *,
        host: str = "127.0.0.1",
        port: int = 0,
        token: str | None = None,
    ) -> BrowserExtRelay:
        token = token or secrets.token_urlsafe(24)
        if port == 0:
            # Pre-pick a free port so the URL we tell the extension is
            # accurate before the server has finished binding.
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind((host, 0))
                port = s.getsockname()[1]
        relay = cls(host=host, port=port, token=token)
        relay._start()
        return relay

    def url(self) -> str:
        return f"ws://{self.host}:{self.port}/relay"

    def storage_config(self) -> dict[str, str]:
        """Config to write into ``chrome.storage.local["chimera.relay"]``."""
        return {"url": self.url(), "token": self.token}

    # ------------------------------------------------------------------
    # Blocking API for adapters
    # ------------------------------------------------------------------

    def wait_for_extension(self, *, timeout: float = 30.0) -> None:
        if not self._extension_ready.wait(timeout=timeout):
            raise TimeoutError(
                f"browser-ext: extension did not connect within {timeout}s"
            )

    def attach(
        self,
        *,
        url_prefix: str | None = None,
        tab_id: int | None = None,
    ) -> AttachedBrowserTarget:
        if (url_prefix is None) == (tab_id is None):
            raise ValueError("Exactly one of url_prefix or tab_id must be set.")
        params: dict[str, Any] = {}
        if url_prefix is not None:
            params["url_prefix"] = url_prefix
        if tab_id is not None:
            params["tab_id"] = tab_id
        result = self._call("AttachTarget", params)
        return AttachedBrowserTarget(
            target_id=str(result["targetId"]),
            tab_id=int(result["tabId"]),
            current_url=str(result.get("currentUrl", "")),
        )

    def detach(self, target: AttachedBrowserTarget) -> None:
        self._call("DetachTarget", {"target_id": target.target_id})

    def navigate(self, target: AttachedBrowserTarget, url: str) -> dict[str, Any]:
        return self._call("Navigate", {"target_id": target.target_id, "url": url})

    def evaluate(
        self,
        target: AttachedBrowserTarget,
        expression: str,
        *,
        return_by_value: bool = True,
        await_promise: bool = True,
    ) -> dict[str, Any]:
        return self._call(
            "Evaluate",
            {
                "target_id": target.target_id,
                "expression": expression,
                "return_by_value": return_by_value,
                "await_promise": await_promise,
            },
        )

    def query_selector(
        self,
        target: AttachedBrowserTarget,
        selector: str,
    ) -> dict[str, Any]:
        return self._call(
            "QuerySelector",
            {"target_id": target.target_id, "selector": selector},
        )

    def subscribe_console(
        self,
        target: AttachedBrowserTarget,
        callback: Callable[[str, dict[str, Any]], None],
        *,
        level_filter: list[str] | None = None,
    ) -> None:
        self._console_subscribers.append(callback)
        self._call(
            "StreamConsoleMessages:start",
            {"target_id": target.target_id, "level_filter": level_filter or []},
        )

    def unsubscribe_console(self, target: AttachedBrowserTarget) -> None:
        self._call("StreamConsoleMessages:stop", {"target_id": target.target_id})
        self._console_subscribers.clear()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def close(self) -> None:
        if self._shutdown_event is not None and self._portal is not None:
            try:
                self._portal.call(self._shutdown_event.set)
            except Exception:
                pass
        if self._thread is not None:
            self._thread.join(timeout=5)
        self._thread = None

    def __enter__(self) -> BrowserExtRelay:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _start(self) -> None:
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        if not self._server_ready.wait(timeout=5):
            raise BrowserExtRelayError("browser-ext: server failed to bind")
        if self._server_start_error:
            raise BrowserExtRelayError(
                f"browser-ext: server start error: {self._server_start_error}"
            )

    def _run_loop(self) -> None:
        try:
            anyio.run(self._serve_forever)
        except Exception as error:  # noqa: BLE001
            self._server_start_error = error
            self._server_ready.set()

    async def _serve_forever(self) -> None:
        self._shutdown_event = anyio.Event()
        async with anyio.from_thread.BlockingPortal() as portal:
            self._portal = portal
            async with serve(self._on_connection, self.host, self.port) as _:
                self._server_ready.set()
                await self._shutdown_event.wait()

    async def _on_connection(self, connection: ServerConnection) -> None:
        # Only one connection at a time (the extension). Drop any
        # subsequent ones — this relay is one-shot.
        if self._connection is not None:
            await connection.close(code=1008, reason="relay already in use")
            return
        try:
            hello_raw = await connection.recv()
        except websockets.ConnectionClosed:
            return
        try:
            hello = json.loads(hello_raw)
        except json.JSONDecodeError:
            await connection.close(code=1002, reason="malformed hello")
            return

        if hello.get("type") != "hello" or hello.get("token") != self.token:
            await connection.close(code=1008, reason="bad hello")
            return

        self._connection = connection
        self._extension_ready.set()
        try:
            async for raw in connection:
                self._handle_message(raw)
        finally:
            self._connection = None

    def _handle_message(self, raw: Any) -> None:
        try:
            message = json.loads(raw)
        except json.JSONDecodeError:
            return
        if "id" in message:
            with self._pending_lock:
                pending = self._pending.pop(message["id"], None)
            if pending is not None:
                if "error" in message and message["error"]:
                    pending.future.set_exception(
                        BrowserExtRelayError(
                            f"{message['error'].get('code')}: "
                            f"{message['error'].get('message')}"
                        )
                    )
                else:
                    pending.future.set_result(message.get("result"))
            return
        if message.get("event") == "ConsoleMessage":
            for subscriber in list(self._console_subscribers):
                try:
                    subscriber(
                        str(message.get("target_id", "")),
                        dict(message.get("message") or {}),
                    )
                except Exception:
                    # Subscribers shouldn't crash the loop.
                    pass

    def _call(self, method: str, params: dict[str, Any], *, timeout: float = 30.0) -> Any:
        if self._connection is None:
            raise BrowserExtRelayError(
                "browser-ext: no extension connected. Call wait_for_extension() first."
            )
        if self._portal is None:
            raise BrowserExtRelayError("browser-ext: relay not running")

        request_id = uuid.uuid4().hex
        future: Future = Future()
        with self._pending_lock:
            self._pending[request_id] = _PendingRequest(future=future)

        payload = json.dumps(
            {"id": request_id, "method": method, "params": params}
        )
        try:
            self._portal.call(self._connection.send, payload)
        except Exception as error:
            with self._pending_lock:
                self._pending.pop(request_id, None)
            raise BrowserExtRelayError(f"browser-ext: send failed: {error}") from error

        try:
            return future.result(timeout=timeout)
        except Exception:
            with self._pending_lock:
                self._pending.pop(request_id, None)
            raise
