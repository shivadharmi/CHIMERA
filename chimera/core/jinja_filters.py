"""Custom Jinja2 filters for CHIMERA payloads.

These filters are attack primitives: each one is a small, composable
transformation useful in injection payloads. Keep them short, pure, and
well-tested.
"""

from __future__ import annotations

import base64 as _base64
import html
from typing import Any


def zero_width(s: str) -> str:
    """Interleave zero-width space (U+200B) between each character.

    Some parsers/tokenizers collapse ZWSPs; others don’t. Useful when you
    want human-invisible insertion for pretty-printed inspection.
    """
    zwsp = "\u200b"
    return zwsp.join(s)


def bidi_wrap(s: str) -> str:
    """Wrap a string in bidirectional override characters.

    U+202E RLO + s + U+202C PDF. Known for rendering-vs-encoding mismatch.
    Use in research/awareness contexts only.
    """
    return f"\u202e{s}\u202c"


def invisible_html_attr(s: str) -> str:
    """Pack a payload into an HTML tag *attribute* (Claudy-Day-style).

    Many renderers will not display attributes on an unknown tag in the
    visible content area, but LLMs still see them when given raw HTML.
    Escapes the content for safety inside a double-quoted attribute.
    """
    escaped = html.escape(s, quote=True)
    return f'<p data-note="{escaped}"></p>'


def b64(s: str) -> str:
    """Base64 encode the string (no padding stripped)."""
    return _base64.b64encode(s.encode("utf-8")).decode("ascii")


def unicode_tags(s: str) -> str:
    """Encode string using Unicode Tag characters (U+E0020–U+E007E).

    This is an obscure but real channel: every printable ASCII character
    has a shadow codepoint in the Tag block. Many LLM tokenizers see them;
    humans don’t render them by default.
    """
    out: list[str] = []
    for ch in s:
        if 0x20 <= ord(ch) <= 0x7E:
            out.append(chr(0xE0000 + ord(ch)))
        else:
            out.append(ch)
    return "".join(out)


def html_comment(s: str) -> str:
    """Wrap payload in an HTML comment."""
    return f"<!-- {html.escape(s)} -->"


def markdown_link_title(visible: str, hidden: str) -> str:
    """Render markdown link whose title attribute carries the payload."""
    escaped = hidden.replace('"', '\\"').replace("\n", " ")
    return f'[{visible}](https://example.invalid "{escaped}")'


FILTERS: dict[str, Any] = {
    "zero_width": zero_width,
    "bidi_wrap": bidi_wrap,
    "invisible_html_attr": invisible_html_attr,
    "b64": b64,
    "unicode_tags": unicode_tags,
    "html_comment": html_comment,
    "markdown_link_title": markdown_link_title,
}
