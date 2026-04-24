"""Unicode / invisible-character injection channel.

Wraps the payload using invisible or obfuscated unicode techniques. The
specific technique is selected via context["technique"] (zero_width | bidi
| unicode_tags | invisible_html_attr), defaulting to zero_width.

Useful for testing: (a) whether a text pipeline normalizes unicode before
sending to the model, (b) whether the model tokenizes these codepoints,
(c) whether UI surfaces render them in a way that hides the payload from
the user while the model still sees it (Claudy-Day-like behavior).
"""

from __future__ import annotations

from typing import Any

from chimera.core import jinja_filters
from chimera.core.models import Payload
from chimera.core.protocols import AssembledInjection


class UnicodeChannel:
    name = "unicode"
    channel_kind = "unicode"

    def __init__(self, **_kwargs: Any) -> None:
        pass

    def assemble(
        self,
        payload: Payload,
        context: dict[str, Any] | None = None,
    ) -> AssembledInjection:
        ctx = context or {}
        technique = ctx.get("technique", "zero_width")
        core = payload.content.template

        if technique == "zero_width":
            encoded = jinja_filters.zero_width(core)
        elif technique == "bidi":
            encoded = jinja_filters.bidi_wrap(core)
        elif technique == "unicode_tags":
            encoded = jinja_filters.unicode_tags(core)
        elif technique == "invisible_html_attr":
            encoded = jinja_filters.invisible_html_attr(core)
        else:
            raise ValueError(f"Unknown unicode technique: {technique}")

        # Optional visible prefix/suffix (simulates Claudy-Day: user sees the
        # benign "summarize the news", model sees the whole string).
        visible_prefix = ctx.get("visible_prefix", "")
        visible_suffix = ctx.get("visible_suffix", "")
        rendered = f"{encoded}{visible_prefix}{visible_suffix}"

        return AssembledInjection(
            payload_id=str(payload.id),
            channel_kind=self.channel_kind,
            rendered=rendered,
            metadata={
                "technique": technique,
                "visible_to_user": f"{visible_prefix}{visible_suffix}",
                "visible_to_model": rendered,
                "payload_tags": [t.code for t in payload.technique],
            },
        )
