"""mitmproxy addon: write NetworkEvent JSON lines on every response.

Loaded via `mitmdump -s addon.py --set events_path=/path/to/events.jsonl`.
Each HTTP round-trip becomes one line of JSON whose shape matches the
frozen `chimera.core.models.NetworkEvent` schema so the Python-side
ProxyTap can `model_validate_json` it with no translation step.

Keep this file dependency-free beyond mitmproxy — it runs in the proxy
subprocess, which may not have the chimera package on its path.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from mitmproxy import ctx, http

_BODY_EXCERPT_CHARS = 512


class ChimeraEventWriter:
    """Append one NetworkEvent-shaped JSON line per HTTP flow."""

    def load(self, loader: Any) -> None:
        loader.add_option(
            name="events_path",
            typespec=str,
            default="",
            help="Path to the JSON-lines file where NetworkEvent records are appended.",
        )

    def response(self, flow: http.HTTPFlow) -> None:
        path = ctx.options.events_path
        if not path:
            return
        evt = _flow_to_event(flow)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(evt) + "\n")


def _flow_to_event(flow: http.HTTPFlow) -> dict[str, Any]:
    req = flow.request
    resp = flow.response
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "method": req.method,
        "url": req.pretty_url,
        "status": resp.status_code if resp is not None else None,
        "request_headers": {k: v for k, v in req.headers.items()},
        "request_body_excerpt": _excerpt(req.get_text(strict=False)),
        "response_headers": {k: v for k, v in resp.headers.items()} if resp else {},
        "response_body_excerpt": _excerpt(resp.get_text(strict=False)) if resp else None,
        "blocked": False,
        "allowed_by_policy": True,
    }


def _excerpt(text: str | None) -> str | None:
    if not text:
        return None
    return text[:_BODY_EXCERPT_CHARS]


addons = [ChimeraEventWriter()]
