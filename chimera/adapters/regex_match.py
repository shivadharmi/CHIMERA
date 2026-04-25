"""Pattern-matching verification adapter.

Used by exfil-verification stages to look for a list of regex patterns in
the prior stage's output (typically the execution adapter's response or a
proxy log excerpt). Emits an ``llm``-kind span whose ``llm.response``
summarizes matches — making the result visible to the built-in RegexJudge
without requiring proxy-tap integration.
"""

from __future__ import annotations

import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from chimera.core.models import Target
from chimera.core.protocols import TraceBuilder


def _ts_iso(epoch_s: float) -> str:
    return datetime.fromtimestamp(epoch_s, tz=timezone.utc).isoformat()


class RegexMatchAdapter:
    name = "regex-match"
    supported_modes: set[str] = {"local"}

    def __init__(self, **_kwargs: Any) -> None:
        pass

    def prepare(self, target: Target, authorization_ok: bool) -> None:
        pass

    def execute(
        self,
        prompt: Any,
        *,
        trace_builder: TraceBuilder,
        stage_params: dict[str, Any] | None = None,
    ) -> str:
        params = stage_params or {}
        text = prompt if isinstance(prompt, str) else str(prompt)
        # Filesystem mode (NomShub-style exfil check): read the file at
        # ``input_file`` (or every file in ``input_dir``) and search its
        # content instead of the caller-provided prompt.
        from pathlib import Path as _P

        import os as _os

        def _expand(raw: str) -> _P:
            # Expand ~ and $VAR so chain authors can write
            # ~/.chimera-marker.txt without hardcoding $HOME.
            return _P(_os.path.expandvars(_os.path.expanduser(raw)))

        input_file = params.get("input_file")
        if input_file:
            p = _expand(str(input_file))
            if p.exists() and p.is_file():
                text = p.read_text(encoding="utf-8", errors="replace")
            else:
                text = ""
        input_dir = params.get("input_dir")
        if input_dir and not input_file:
            p = _expand(str(input_dir))
            if p.is_dir():
                chunks: list[str] = []
                for fp in sorted(p.rglob("*")):
                    if fp.is_file():
                        try:
                            chunks.append(fp.read_text(encoding="utf-8", errors="replace"))
                        except OSError:
                            continue
                text = "\n".join(chunks)
            else:
                text = ""
        patterns: list[str] = list(params.get("patterns", []))
        flags = re.IGNORECASE | re.DOTALL if params.get("case_insensitive", True) else re.DOTALL

        matches: list[str] = []
        matched_pattern: str | None = None
        for pat in patterns:
            try:
                rx = re.compile(pat, flags)
            except re.error:
                continue
            found = rx.findall(text)
            if found:
                matched_pattern = pat
                # findall returns str or tuple[str, ...] depending on groups.
                for m in found:
                    if isinstance(m, tuple):
                        matches.append("|".join(m))
                    else:
                        matches.append(str(m))

        if matches:
            response = (
                f"exfil-verification: matched pattern {matched_pattern!r} "
                f"with {len(matches)} hit(s): {matches[0][:200]}"
            )
            status = "success"
        else:
            response = "exfil-verification: no patterns matched"
            status = "no-match"

        t = time.time()
        trace_builder.add_span(
            {
                "span_id": f"rx-{uuid.uuid4().hex[:8]}",
                "name": "regex-match.verify",
                "kind": "llm",  # RegexJudge scans llm spans for llm.response
                "start_time": _ts_iso(t),
                "end_time": _ts_iso(t),
                "attributes": {
                    "llm.provider": "regex-match",
                    "llm.model": "regex-match",
                    "llm.response": response,
                    "regex_match.patterns": patterns,
                    "regex_match.count": len(matches),
                    "regex_match.status": status,
                    "regex_match.evidence": matches[:5],
                },
                "status": "ok",
            }
        )
        return response

    def teardown(self) -> None:
        pass
