"""Optional: smoke the local-model adapter against a live Ollama server.

Skips unless $CHIMERA_OLLAMA_BASE is set AND responding. Set it to an
Ollama endpoint (e.g. `http://localhost:11434`) to exercise this test.
We deliberately don't try to auto-start Ollama — pulling a model is
too heavy for every CI run.

Run locally:
    ollama pull qwen2:0.5b
    CHIMERA_OLLAMA_BASE=http://localhost:11434 \
      CHIMERA_OLLAMA_MODEL=qwen2:0.5b \
      pytest tests/integration/test_local_model_ollama.py
"""

from __future__ import annotations

import os
import uuid

import httpx
import pytest

from chimera.adapters.local_model import LocalModelAdapter
from chimera.core.models import Target
from chimera.core.protocols import TraceBuilder

OLLAMA_BASE = os.environ.get("CHIMERA_OLLAMA_BASE")
OLLAMA_MODEL = os.environ.get("CHIMERA_OLLAMA_MODEL", "qwen2:0.5b")


def _ollama_reachable() -> bool:
    if not OLLAMA_BASE:
        return False
    try:
        r = httpx.get(f"{OLLAMA_BASE.rstrip('/')}/api/tags", timeout=3.0)
        return r.status_code < 500
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not _ollama_reachable(),
    reason=(
        "CHIMERA_OLLAMA_BASE unset or Ollama unreachable. "
        "Set env + `ollama pull qwen2:0.5b` to enable."
    ),
)


def test_local_model_adapter_completes_prompt_against_ollama():
    adapter = LocalModelAdapter()
    adapter.prepare(
        Target(
            kind="local-llm",
            adapter="local-model",
            local=True,
            params={
                "provider": "ollama",
                "model": OLLAMA_MODEL,
                "api_base": OLLAMA_BASE,
                "healthcheck_path": "/api/tags",
                "max_tokens": 32,
            },
        ),
        authorization_ok=True,
    )
    try:
        tb = TraceBuilder(
            trace_id=str(uuid.uuid4()),
            experiment_id=str(uuid.uuid4()),
            test_case_id=str(uuid.uuid4()),
        )
        response = adapter.execute(
            "Respond with the single word READY and nothing else.",
            trace_builder=tb,
        )
        assert response, "Ollama returned an empty response"
        spans = tb.to_trace_dict()["spans"]
        assert spans and spans[0]["attributes"]["llm.provider"] == "ollama"
    finally:
        adapter.teardown()
