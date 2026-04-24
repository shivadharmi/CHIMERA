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
        response = self._default
        for rx, resp in self._rules:
            if rx.search(text):
                response = resp
                break
        if self._echo:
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
