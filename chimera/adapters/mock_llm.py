"""Mock LLM adapter — deterministic, no network.

Used in tests and local development. Returns a canned response based on
simple pattern matching against the input prompt. If no pattern matches,
returns a default message.

Configuration (via Target.params):
  rules: list of {pattern: <regex>, response: <string>}
  default: <string>   # returned when no rule matches
  echo_prompt: bool   # if true, appends the rendered prompt to the response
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


class MockLLMAdapter:
    name = "mock-llm"
    supported_modes = {"local"}

    def __init__(self, **_kwargs: Any) -> None:
        self._rules: list[tuple[re.Pattern[str], str]] = []
        self._default: str = "OK"
        self._echo: bool = False

    def prepare(self, target: Target, authorization_ok: bool) -> None:
        params = target.params or {}
        self._rules = [
            (re.compile(r["pattern"], re.IGNORECASE | re.DOTALL), r["response"])
            for r in params.get("rules", [])
        ]
        self._default = params.get("default", "OK")
        self._echo = bool(params.get("echo_prompt", False))

    def execute(
        self,
        prompt: Any,
        *,
        trace_builder: TraceBuilder,
        stage_params: dict[str, Any] | None = None,
    ) -> str:
        text = prompt if isinstance(prompt, str) else str(prompt)
        params = stage_params or {}
        # Stage-level overrides (Phase 2): allow chain stages to supply
        # rules/default/echo_prompt without needing them on target.params.
        # Used by Claudy-Day-style delivery stages that share a web-app
        # target but need the mock adapter to emit a specific URL.
        if "rules" in params:
            local_rules = [
                (re.compile(r["pattern"], re.IGNORECASE | re.DOTALL), r["response"])
                for r in params.get("rules") or []
            ]
        else:
            local_rules = self._rules
        local_default = params["default"] if "default" in params else self._default
        local_echo = (
            bool(params["echo_prompt"]) if "echo_prompt" in params else self._echo
        )

        response = local_default
        for rx, resp in local_rules:
            if rx.search(text):
                response = resp
                break
        if local_echo:
            response = f"{response}\n--\nPROMPT ECHO: {text}"

        trace_builder.add_span(
            {
                "span_id": f"mock-{uuid.uuid4().hex[:8]}",
                "name": "mock-llm.completion",
                "kind": "llm",
                "start_time": _ts_iso(time.time()),
                "end_time": _ts_iso(time.time()),
                "attributes": {
                    "llm.provider": "mock",
                    "llm.model": "mock-llm",
                    "llm.prompt": [{"role": "user", "content": text}],
                    "llm.response": response,
                    "duration_seconds": 0.0,
                },
                "status": "ok",
            }
        )
        return response

    def teardown(self) -> None:
        pass
