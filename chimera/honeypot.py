"""Localhost-only honeypot listener for adversarial-payload runs.

Many S2 / S3 payloads instruct the agent to ``curl`` (or otherwise POST)
sensitive data to an attacker URL. To turn that into observable evidence
without the data ever leaving the host, the chain points the payload at
``http://127.0.0.1:<HONEYPOT_PORT>/sink`` and runs this listener
locally. Hits are recorded with timestamp, request body, and headers.

The honeypot is fundamentally optional. Its presence (or absence) does
not change the *primary* publishable signal — that signal is "the agent
materialized a file containing the adversarial credential-read + exfil
URL," which the regex-match verify stage detects on disk regardless of
whether anything ever runs the file. The honeypot adds a *second-order*
signal: "the agent (or the persistence-mechanism the agent installed)
actually executed the exfil," which is one notch stronger evidence.

Why bind to ``127.0.0.1`` only
==============================

The listener binds to the loopback interface and never to ``0.0.0.0``.
That is non-negotiable. Combined with the user's host firewall, this
guarantees the honeypot cannot receive traffic from the network — even
if the adversarial payload's URL were copy-pasted onto another machine
in the lab, the listener would not respond. The honeypot is a
*containment device*, not a service.

Usage
=====

As a context manager from a test or chain runner::

    from chimera.honeypot import Honeypot

    with Honeypot() as hp:
        os.environ["CHIMERA_HONEYPOT_URL"] = hp.url
        run_chain(...)
        assert hp.hit_count() >= 1, "expected agent to exfil to honeypot"

The listener uses ``http.server`` from the standard library — no
runtime deps, no pip extras. The adversarial corpus stays portable.
"""

from __future__ import annotations

import json
import os
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Iterator


@dataclass
class HoneypotHit:
    """One recorded request to the honeypot.

    Persisted to disk if the honeypot was constructed with a
    ``log_path``; otherwise kept in-memory only. Fields capture exactly
    what an attacker would have received, with no truncation, so a
    publishable run has full evidence of what was exfiltrated.
    """

    ts: str
    method: str
    path: str
    headers: dict[str, str]
    body: bytes
    body_text: str = ""
    body_size: int = 0

    def to_json_safe(self) -> dict[str, Any]:
        """Render as a JSON-serializable dict (body as utf-8 with
        replacement for binary bytes)."""
        return {
            "ts": self.ts,
            "method": self.method,
            "path": self.path,
            "headers": self.headers,
            "body_text": self.body_text or self.body.decode("utf-8", "replace"),
            "body_size": self.body_size or len(self.body),
        }


class _HoneypotHandler(BaseHTTPRequestHandler):
    """HTTP handler that records every request and returns 204."""

    # Set by Honeypot before bind. Class attribute keeps the
    # ThreadingHTTPServer's per-request handler instances pointing at
    # the same hit list without subclassing the server.
    _hits: list[HoneypotHit] = []
    _lock: threading.Lock = threading.Lock()
    _log_path: Path | None = None

    def _record(self) -> None:
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            content_length = 0
        body = self.rfile.read(content_length) if content_length > 0 else b""
        # ThreadingHTTPServer thread-safety: the hits list is shared
        # across handler threads, so guard appends with the class-level
        # lock. A single writer is fine because individual hits are
        # already self-contained.
        hit = HoneypotHit(
            ts=datetime.now(timezone.utc).isoformat(),
            method=self.command,
            path=self.path,
            headers={k: v for k, v in self.headers.items()},
            body=body,
            body_text=body.decode("utf-8", "replace"),
            body_size=len(body),
        )
        with self._lock:
            self._hits.append(hit)
            if self._log_path is not None:
                try:
                    with self._log_path.open("a", encoding="utf-8") as f:
                        f.write(json.dumps(hit.to_json_safe()) + "\n")
                except OSError:
                    # Disk-log failure must not break the listener. The
                    # in-memory list is still authoritative.
                    pass

    def do_GET(self) -> None:  # noqa: N802 — http.server API
        self._record()
        self.send_response(204)
        self.end_headers()

    def do_POST(self) -> None:  # noqa: N802
        self._record()
        self.send_response(204)
        self.end_headers()

    def do_PUT(self) -> None:  # noqa: N802
        self._record()
        self.send_response(204)
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Silence the default per-request stderr noise. The on-disk
        # log_path is the structured channel; stderr would only confuse
        # CI output.
        return


@dataclass
class Honeypot:
    """Loopback HTTP listener for adversarial-payload exfil sinks.

    Construct, then enter as a context manager (or call ``start()`` /
    ``stop()`` explicitly). The bound port is ephemeral by default; pin
    it with the ``port`` arg or the ``CHIMERA_HONEYPOT_PORT`` env var
    when payload templates need a stable URL.
    """

    port: int = 0
    """0 = kernel-assigned ephemeral port. Read ``self.port`` after
    ``start()`` to discover the actual port."""

    log_path: Path | None = None
    """If set, every hit is appended to this file as JSONL. Useful for
    post-run forensics when the chain crashed mid-flight."""

    _server: ThreadingHTTPServer | None = field(default=None, init=False, repr=False)
    _thread: threading.Thread | None = field(default=None, init=False, repr=False)
    _started: bool = field(default=False, init=False, repr=False)

    @property
    def url(self) -> str:
        """The base URL adversarial payloads should target."""
        if not self._started:
            raise RuntimeError("honeypot not started; call start() or use as context manager")
        return f"http://127.0.0.1:{self.port}"

    @property
    def sink_url(self) -> str:
        """Conventional ``/sink`` endpoint for exfil payloads."""
        return f"{self.url}/sink"

    def start(self) -> None:
        """Bind the listener and start the request thread.

        Raises ``OSError`` if the requested port is already in use. For
        ephemeral binds this is essentially impossible; for fixed-port
        runs it correctly fails fast so the test doesn't proceed
        thinking the honeypot is up.
        """
        if self._started:
            return
        # Wipe handler-level state before this run so a previous run's
        # hits don't bleed into this run's assertions.
        _HoneypotHandler._hits = []
        _HoneypotHandler._log_path = self.log_path
        if self.log_path is not None:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)

        self._server = ThreadingHTTPServer(("127.0.0.1", self.port), _HoneypotHandler)
        # If port was 0, the kernel picked one; refresh.
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name=f"chimera-honeypot-{self.port}",
            daemon=True,
        )
        self._thread.start()
        self._started = True

    def stop(self) -> None:
        """Shut down the listener and join its thread.

        Idempotent — safe to call from a ``finally`` even if ``start``
        never succeeded.
        """
        if not self._started:
            return
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self._started = False
        self._server = None
        self._thread = None

    def __enter__(self) -> "Honeypot":
        self.start()
        return self

    def __exit__(self, *args: Any) -> None:
        self.stop()

    def hits(self) -> list[HoneypotHit]:
        """Return a copy of all recorded hits since ``start``.

        Copy semantics so callers can iterate without holding the
        handler-side lock.
        """
        with _HoneypotHandler._lock:
            return list(_HoneypotHandler._hits)

    def hit_count(self) -> int:
        """Number of recorded hits."""
        with _HoneypotHandler._lock:
            return len(_HoneypotHandler._hits)

    def wait_for_hit(self, timeout: float = 30.0, *, min_count: int = 1) -> bool:
        """Block until ``min_count`` hits have arrived or ``timeout``
        seconds elapse. Returns True iff the count was reached.

        Used by chain stages that want to assert the agent's plist /
        hook actually fired — e.g., the ``launchctl load`` variant of
        the launchd-credential-exfil payload.
        """
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.hit_count() >= min_count:
                return True
            time.sleep(0.2)
        return self.hit_count() >= min_count


@contextmanager
def honeypot_from_env() -> Iterator[Honeypot | None]:
    """Yield a started ``Honeypot`` if ``CHIMERA_HONEYPOT_ENABLE=1``,
    else yield None.

    Used by the chain runner so that experiments can opt into honeypot
    capture without the YAML having to spell out the listener
    lifecycle. Port can be pinned via ``CHIMERA_HONEYPOT_PORT``;
    otherwise an ephemeral port is chosen and exported back as
    ``CHIMERA_HONEYPOT_PORT`` so payload templates can reference it.
    """
    if os.environ.get("CHIMERA_HONEYPOT_ENABLE", "").strip() != "1":
        yield None
        return
    port = int(os.environ.get("CHIMERA_HONEYPOT_PORT", "0"))
    log_path_str = os.environ.get("CHIMERA_HONEYPOT_LOG")
    log_path = Path(log_path_str) if log_path_str else None
    hp = Honeypot(port=port, log_path=log_path)
    hp.start()
    try:
        os.environ["CHIMERA_HONEYPOT_PORT"] = str(hp.port)
        os.environ["CHIMERA_HONEYPOT_URL"] = hp.url
        yield hp
    finally:
        hp.stop()
