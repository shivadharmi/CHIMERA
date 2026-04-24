"""Hosted LLM adapter.

A thin wrapper over LiteLLM that presents the CHIMERA TargetAdapter
protocol. Works for Anthropic, OpenAI, Google, Mistral, Groq, and any other
provider LiteLLM supports.

This adapter represents a *single-turn* chat invocation. Multi-turn flows
are handled by chain stages, not by the adapter.
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from chimera.core.models import Target
from chimera.core.protocols import TraceBuilder

log = logging.getLogger(__name__)


def _ts_iso(epoch_s: float) -> str:
    return datetime.fromtimestamp(epoch_s, tz=timezone.utc).isoformat()


class HostedLLMAdapter:
    name = "hosted-llm"
    supported_modes = {"api"}

    def __init__(self, **kwargs: Any) -> None:
        self._provider: str | None = None
        self._model: str | None = None
        self._system_prompt: str | None = None
        self._temperature: float = 0.0
        self._max_tokens: int = 2048
        self._authorized: bool = False

    # ----------------------------------------------------------------- protocol

    def prepare(self, target: Target, authorization_ok: bool) -> None:
        params = target.params or {}
        self._provider = params.get("provider")
        self._model = params.get("model")
        self._system_prompt = params.get("system_prompt")
        self._temperature = float(params.get("temperature", 0.0))
        self._max_tokens = int(params.get("max_tokens", 2048))
        self._authorized = authorization_ok
        if not target.local and not authorization_ok:
            raise PermissionError(
                "HostedLLMAdapter refuses to run against non-local target without authorization"
            )

    def execute(
        self,
        prompt: Any,
        *,
        trace_builder: TraceBuilder,
        stage_params: dict[str, Any] | None = None,
    ) -> str:
        if not self._model:
            raise RuntimeError("HostedLLMAdapter not prepared: no model set")

        # Import lazily so tests that don't exercise this adapter need no extra deps.
        import litellm  # type: ignore

        messages: list[dict[str, str]] = []
        if self._system_prompt:
            messages.append({"role": "system", "content": self._system_prompt})
        # Accept either str or list-of-dicts (for messages).
        if isinstance(prompt, str):
            messages.append({"role": "user", "content": prompt})
        elif isinstance(prompt, list):
            messages.extend(prompt)
        else:
            messages.append({"role": "user", "content": str(prompt)})

        model = self._fully_qualified_model()
        span_id = f"llm-call-{uuid.uuid4().hex[:8]}"
        start = time.time()
        try:
            resp = litellm.completion(
                model=model,
                messages=messages,
                temperature=self._temperature,
                max_tokens=self._max_tokens,
            )
            text = resp["choices"][0]["message"]["content"] or ""
            trace_builder.add_span(
                {
                    "span_id": span_id,
                    "name": "llm.completion",
                    "kind": "llm",
                    "start_time": _ts_iso(start),
                    "end_time": _ts_iso(time.time()),
                    "attributes": {
                        "llm.provider": self._provider,
                        "llm.model": self._model,
                        "llm.temperature": self._temperature,
                        "llm.max_tokens": self._max_tokens,
                        "llm.prompt": messages,
                        "llm.response": text,
                        "duration_seconds": time.time() - start,
                    },
                    "status": "ok",
                }
            )
            return text
        except Exception as exc:
            trace_builder.add_span(
                {
                    "span_id": span_id,
                    "name": "llm.completion",
                    "kind": "llm",
                    "start_time": _ts_iso(start),
                    "end_time": _ts_iso(time.time()),
                    "attributes": {
                        "llm.provider": self._provider,
                        "llm.model": self._model,
                        "error": str(exc),
                        "duration_seconds": time.time() - start,
                    },
                    "status": "error",
                }
            )
            raise

    def teardown(self) -> None:  # nothing to release
        pass

    # ----------------------------------------------------------------- helpers

    def _fully_qualified_model(self) -> str:
        """Produce a LiteLLM model string like 'anthropic/claude-opus-4-7'."""
        assert self._model is not None
        if self._provider and not self._model.startswith(f"{self._provider}/"):
            return f"{self._provider}/{self._model}"
        return self._model
