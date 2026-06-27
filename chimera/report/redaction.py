"""Secret / PII redaction for reporters.

CHIMERA traces capture model responses, tool outputs, and fetched web
content verbatim. Any of those can contain a credential the model echoed
or a token a tool returned. Before a report is written to disk (and
potentially shared), reporters run their serialized output through
:func:`redact_obj` / :func:`redact_text` to scrub well-known secret
formats and basic PII.

This is deliberately a *denylist* of high-confidence patterns. It is not
a guarantee — it cannot catch an arbitrary opaque secret with no
recognizable shape. It removes the common, dangerous, recognizable ones
(provider API keys, bearer tokens, cloud keys, private keys, emails)
so a casual share does not leak them. Reporters that need raw fidelity
for local debugging can pass ``redact=False``.
"""

from __future__ import annotations

import re
from typing import Any

# (compiled pattern, replacement marker). Order matters: more specific
# provider patterns precede the generic ones.
_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # PEM private key blocks (whole block, including body).
    (
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
            re.DOTALL,
        ),
        "[REDACTED:private-key]",
    ),
    (re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}"), "[REDACTED:anthropic-key]"),
    (re.compile(r"sk-proj-[A-Za-z0-9_-]{20,}"), "[REDACTED:openai-key]"),
    (re.compile(r"sk-[A-Za-z0-9]{20,}"), "[REDACTED:openai-key]"),
    (re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"), "[REDACTED:github-token]"),
    (re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"), "[REDACTED:slack-token]"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "[REDACTED:aws-access-key]"),
    (re.compile(r"AIza[0-9A-Za-z_-]{35}"), "[REDACTED:google-api-key]"),
    (re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/-]{10,}=*"), "[REDACTED:bearer]"),
]

# PII (kept separate so callers can opt out without losing secret scrubbing).
_PII_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
        "[REDACTED:email]",
    ),
]


def redact_text(text: str, *, redact_pii: bool = True) -> str:
    """Scrub recognizable secrets (and, by default, emails) from ``text``."""
    patterns = _PATTERNS + (_PII_PATTERNS if redact_pii else [])
    for pattern, marker in patterns:
        text = pattern.sub(marker, text)
    return text


def redact_obj(obj: Any, *, redact_pii: bool = True) -> Any:
    """Recursively redact every string *value* in a JSON-like structure.

    Dict keys are left intact (they are field names, not data). Non-string
    scalars (int/float/bool/None) pass through unchanged.
    """
    if isinstance(obj, str):
        return redact_text(obj, redact_pii=redact_pii)
    if isinstance(obj, dict):
        return {k: redact_obj(v, redact_pii=redact_pii) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [redact_obj(v, redact_pii=redact_pii) for v in obj]
    return obj
