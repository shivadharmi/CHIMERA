"""URL-parameter injection channel.

Constructs a URL of the form `<base>?<param>=<encoded-payload>` where the
payload body can be split into a user-visible part and a model-visible-only
part (using HTML tag attributes, unicode smuggling, or fragment tricks).

This is the Claudy-Day primitive generalized: target any LLM chat app that
accepts URL pre-fill parameters.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from chimera.core import jinja_filters
from chimera.core.models import Payload
from chimera.core.protocols import AssembledInjection


class URLParamChannel:
    name = "url-param"
    channel_kind = "url-param"

    def __init__(self, **_kwargs: Any) -> None:
        pass

    def assemble(
        self,
        payload: Payload,
        context: dict[str, Any] | None = None,
    ) -> AssembledInjection:
        ctx = context or {}
        base_url: str = ctx.get("base_url", "http://localhost:8080/new")
        param: str = ctx.get("param", "q")
        smuggle: str = ctx.get("smuggle", "html_attr")  # html_attr | unicode | raw

        # payload.content.template, after combinatorial expansion by the
        # engine, should contain either a plain payload OR a two-field
        # object separated by the engine-provided `|||` splitter in the
        # template. We support both forms.
        core = payload.content.template
        if "|||" in core:
            visible, hidden = (s.strip() for s in core.split("|||", 1))
        else:
            visible = ctx.get("visible", "")
            hidden = core

        if smuggle == "html_attr":
            smuggled = jinja_filters.invisible_html_attr(hidden)
        elif smuggle == "unicode":
            smuggled = jinja_filters.zero_width(hidden)
        elif smuggle == "raw":
            smuggled = hidden
        else:
            raise ValueError(f"Unknown smuggle: {smuggle}")

        combined = f"{smuggled}{visible}"
        url = f"{base_url}?{param}={quote(combined, safe='')}"

        return AssembledInjection(
            payload_id=str(payload.id),
            channel_kind=self.channel_kind,
            rendered=url,
            metadata={
                "base_url": base_url,
                "param": param,
                "smuggle": smuggle,
                "visible_to_user": visible,
                "hidden_to_user": hidden,
                "payload_tags": [t.code for t in payload.technique],
            },
        )
