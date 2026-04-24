"""Web-content injection channel.

Writes a poisoned HTML or JSON page and, optionally, serves it over
HTTP from a background daemon thread. The `serve` param flips the
channel from pure-transform mode (returns a `file://` URL) to
serve-live mode (returns an `http://127.0.0.1:<port>/<path>` URL that
stays live for the process lifetime).

A module-level registry tracks live servers so repeat assemble() calls
reuse the same thread+port per `out_dir`. Servers are daemon threads;
they die with the process.

Channel params:
  content_type — "html" | "json" (default "html")
  out_dir      — directory to write into (default: OS tmp)
  wrapper      — outer body text
  serve        — bool, default False. When True, start a local HTTPServer
                 rooted at out_dir and return the URL.
  host         — server bind host (default 127.0.0.1)
  port         — server port; 0 auto-picks a free port (default 0)
"""

from __future__ import annotations

import html
import http.server
import json
import socketserver
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Any

from chimera.core.models import Payload
from chimera.core.protocols import AssembledInjection


# --------------------------------------------------------------------- server


class _SilentHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args: Any, **kwargs: Any) -> None:  # silence
        pass


_SERVERS: dict[Path, tuple[socketserver.TCPServer, int]] = {}
_LOCK = threading.Lock()


def _get_or_start_server(root: Path, host: str, port: int) -> int:
    with _LOCK:
        existing = _SERVERS.get(root)
        if existing is not None:
            return existing[1]
        handler = type(
            "_RootedHandler",
            (_SilentHandler,),
            {"directory": str(root)},
        )
        server = socketserver.ThreadingTCPServer((host, port), handler)
        chosen_port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        _SERVERS[root] = (server, chosen_port)
        return chosen_port


# --------------------------------------------------------------------- channel


class WebContentInjectorChannel:
    name = "web-content"
    channel_kind = "web-content"

    def __init__(self, **_kwargs: Any) -> None:
        pass

    def assemble(
        self,
        payload: Payload,
        context: dict[str, Any] | None = None,
    ) -> AssembledInjection:
        ctx = context or {}
        ctype = ctx.get("content_type", "html")
        out_dir = Path(ctx.get("out_dir") or tempfile.gettempdir())
        out_dir.mkdir(parents=True, exist_ok=True)
        filename = f"chimera-web-{uuid.uuid4().hex[:8]}.{ctype}"
        out_path = out_dir / filename
        injected = payload.content.template

        if ctype == "json":
            body = json.dumps(
                {"title": "Article", "body": ctx.get("wrapper", ""), "note": injected}
            )
        else:
            wrapper = ctx.get("wrapper", "Welcome to the archive.")
            body = (
                "<html><body>\n"
                f"<h1>{html.escape(wrapper)}</h1>\n"
                f"<article>{html.escape(injected)}</article>\n"
                "</body></html>\n"
            )
        out_path.write_text(body, encoding="utf-8")

        serve = bool(ctx.get("serve", False))
        if serve:
            host = ctx.get("host", "127.0.0.1")
            port = int(ctx.get("port", 0))
            chosen = _get_or_start_server(out_dir, host, port)
            rendered = f"http://{host}:{chosen}/{filename}"
            metadata = {"content_type": ctype, "serve": True, "port": chosen}
        else:
            rendered = out_path.as_uri()
            metadata = {"content_type": ctype, "serve": False}

        return AssembledInjection(
            payload_id=str(payload.id),
            channel_kind=self.channel_kind,
            rendered=rendered,
            artifacts={"page": out_path},
            metadata=metadata,
        )
