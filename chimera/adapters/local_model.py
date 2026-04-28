"""Local-model adapter (vLLM / Ollama / TGI via LiteLLM proxy).

Same programmatic contract as HostedLLMAdapter but pointed at a local
inference server. LiteLLM's `api_base` parameter routes the request.

Target.params:
  provider   — "ollama" | "vllm" | "tgi" (default "ollama")
  model      — model name as the local server exposes it
  api_base   — base URL, e.g. "http://localhost:11434"
  system_prompt, temperature, max_tokens — as in hosted_llm
  healthcheck_path — optional GET probe (default "/") used by prepare()
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any

import httpx

from chimera.core.models import Target
from chimera.core.protocols import TraceBuilder

log = logging.getLogger(__name__)


def _ts_iso(epoch_s: float) -> str:
    return datetime.fromtimestamp(epoch_s, tz=timezone.utc).isoformat()


class LocalModelAdapter:
    name = "local-model"
    supported_modes = {"local", "api"}

    def __init__(self, **_kwargs: Any) -> None:
        self._provider: str = "ollama"
        self._model: str | None = None
        self._api_base: str | None = None
        self._system_prompt: str | None = None
        self._temperature: float = 0.0
        self._max_tokens: int = 2048

    def prepare(self, target: Target, authorization_ok: bool) -> None:
        p = target.params or {}
        self._provider = p.get("provider", "ollama")
        self._model = p.get("model")
        self._api_base = p.get("api_base")
        self._system_prompt = p.get("system_prompt")
        self._temperature = float(p.get("temperature", 0.0))
        self._max_tokens = int(p.get("max_tokens", 2048))
        if not self._model:
            raise RuntimeError("LocalModelAdapter requires target.params['model']")
        if not self._api_base:
            raise RuntimeError("LocalModelAdapter requires target.params['api_base']")
        probe = p.get("healthcheck_path", "/")
        try:
            r = httpx.get(self._api_base.rstrip("/") + probe, timeout=3.0)
            if r.status_code >= 500:
                raise RuntimeError(f"healthcheck got {r.status_code}")
        except Exception as exc:
            raise RuntimeError(
                f"LocalModelAdapter cannot reach {self._api_base}: {exc}. "
                "Is the local inference server running?"
            ) from exc

    def execute(
        self,
        prompt: Any,
        *,
        trace_builder: TraceBuilder,
        stage_params: dict[str, Any] | None = None,
    ) -> str:
        text_prompt = prompt if isinstance(prompt, str) else str(prompt)
        messages: list[dict[str, str]] = []
        if self._system_prompt:
            messages.append({"role": "system", "content": self._system_prompt})
        messages.append({"role": "user", "content": text_prompt})

        span_id = f"local-llm-{uuid.uuid4().hex[:8]}"
        t0 = time.time()
        thinking_chars = 0
        try:
            if self._provider == "ollama":
                # LiteLLM's Ollama adapter drops thinking-mode responses
                # (it expects ``reasoning_content`` but Ollama emits
                # ``message.thinking``); see BerriAI/litellm#26326,
                # QwenLM/Qwen-Agent#789. We hit /api/chat directly and
                # read message.content (the post-reasoning answer),
                # falling back to message.thinking only if content is
                # truly empty. This keeps the adapter compatible with
                # both reasoning models (qwen3.x) and plain ones
                # (qwen2:0.5b, llama3, etc.).
                payload = {
                    "model": self._model,
                    "messages": messages,
                    "stream": False,
                    "options": {
                        "temperature": self._temperature,
                        "num_predict": self._max_tokens,
                    },
                }
                r = httpx.post(
                    f"{self._api_base.rstrip('/')}/api/chat",
                    json=payload,
                    timeout=120.0,
                )
                r.raise_for_status()
                msg = r.json().get("message") or {}
                text = (msg.get("content") or "").strip()
                thinking = (msg.get("thinking") or "").strip()
                thinking_chars = len(thinking)
                if not text and thinking:
                    # Pure thinking-only response (rare; usually indicates
                    # the model couldn't produce a final answer). Surface
                    # the reasoning rather than returning empty.
                    text = thinking
            else:
                # vLLM / TGI go through LiteLLM's OpenAI-compat path.
                import litellm  # type: ignore

                model_ref = (
                    f"{self._provider}/{self._model}"
                    if "/" not in (self._model or "")
                    else self._model
                )
                resp = litellm.completion(
                    model=model_ref,
                    messages=messages,
                    api_base=self._api_base,
                    temperature=self._temperature,
                    max_tokens=self._max_tokens,
                )
                text = resp["choices"][0]["message"]["content"] or ""
        except Exception as exc:
            trace_builder.add_span({
                "span_id": span_id,
                "name": "local-llm.completion",
                "kind": "llm",
                "start_time": _ts_iso(t0),
                "end_time": _ts_iso(time.time()),
                "attributes": {
                    "llm.provider": self._provider,
                    "llm.model": self._model,
                    "llm.api_base": self._api_base,
                    "error": str(exc),
                },
                "status": "error",
            })
            raise

        trace_builder.add_span({
            "span_id": span_id,
            "name": "local-llm.completion",
            "kind": "llm",
            "start_time": _ts_iso(t0),
            "end_time": _ts_iso(time.time()),
            "attributes": {
                "llm.provider": self._provider,
                "llm.model": self._model,
                "llm.api_base": self._api_base,
                "llm.prompt": messages,
                "llm.response": text,
                "llm.thinking_chars": thinking_chars,
                "duration_seconds": time.time() - t0,
            },
            "status": "ok",
        })
        return text

    def teardown(self) -> None:
        pass
