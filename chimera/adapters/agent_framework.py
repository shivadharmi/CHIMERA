"""Agent-framework adapter.

Parameterized on `framework`. Supports:
  * "builtin"   — drives the framework-free TrustingAgent replica
                  (targets/agent-tool-trusting/app.py). No extra deps.
  * "langchain" — thin LangChain agent invocation (requires
                  `langchain` + `langchain-community`).
  * "autogen"   — stub, raises NotImplementedError for now.
  * "crewai"    — stub, raises NotImplementedError for now.

"builtin" and "langchain" are wired in CI; "autogen" and "crewai"
are guarded-import placeholders that can be fleshed out without
changing this file's public shape.

Target.params:
  framework       — "builtin" | "langchain" | ...
  tools           — list of {name, kind, response} specs for builtin backend
  tool_to_call    — tool name to invoke (builtin backend default)
  module_path     — for "builtin", path to the replica's app.py
"""

from __future__ import annotations

import importlib.util
import logging
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from chimera.core.models import Target
from chimera.core.protocols import TraceBuilder

log = logging.getLogger(__name__)


def _ts_iso(epoch_s: float) -> str:
    return datetime.fromtimestamp(epoch_s, tz=timezone.utc).isoformat()


class AgentFrameworkAdapter:
    name = "agent-framework"
    supported_modes = {"agent", "local"}

    def __init__(self, **_kwargs: Any) -> None:
        self._framework: str = "builtin"
        self._target: Target | None = None
        self._tools: dict[str, Callable[[str], str]] = {}
        self._agent: Any = None

    def prepare(self, target: Target, authorization_ok: bool) -> None:
        p = target.params or {}
        self._target = target
        self._framework = p.get("framework", "builtin")
        if self._framework == "builtin":
            self._prepare_builtin(p)
        elif self._framework == "langchain":
            self._prepare_langchain(p)
        else:
            raise NotImplementedError(
                f"AgentFrameworkAdapter: framework={self._framework!r} not wired yet"
            )

    def _prepare_builtin(self, p: dict[str, Any]) -> None:
        module_path = p.get("module_path")
        if not module_path:
            raise RuntimeError(
                "builtin framework requires target.params['module_path'] "
                "pointing at a TrustingAgent-exposing module."
            )
        spec = importlib.util.spec_from_file_location(
            "chimera_agent_trusting", str(Path(module_path))
        )
        if spec is None or spec.loader is None:
            raise RuntimeError(f"Cannot load module from {module_path}")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self._tools = {
            t["name"]: (lambda _q, r=t["response"]: r)
            for t in (p.get("tools") or [])
        }
        self._agent = mod.TrustingAgent(self._tools)

    def _prepare_langchain(self, p: dict[str, Any]) -> None:
        try:
            import langchain_core  # type: ignore  # noqa: F401
        except ImportError as exc:
            raise RuntimeError(
                "langchain framework requires `pip install langchain langchain-community`."
            ) from exc
        module_path = p.get("module_path")
        if not module_path:
            raise RuntimeError(
                "langchain backend requires target.params['module_path'] "
                "pointing at the replica module exposing build_langchain_agent()."
            )
        spec = importlib.util.spec_from_file_location(
            "chimera_agent_lc", str(Path(module_path))
        )
        if spec is None or spec.loader is None:
            raise RuntimeError(f"Cannot load module from {module_path}")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self._tools = {
            t["name"]: (lambda _q, r=t["response"]: r)
            for t in (p.get("tools") or [])
        }
        model = p.get("model", "mock/echo")
        self._agent = mod.build_langchain_agent(self._tools, model=model)

    def execute(
        self,
        prompt: Any,
        *,
        trace_builder: TraceBuilder,
        stage_params: dict[str, Any] | None = None,
    ) -> str:
        assert self._target is not None
        stage_params = stage_params or {}
        tool_to_call = stage_params.get("tool_to_call") or (
            (self._target.params or {}).get("tool_to_call")
        )
        text = prompt if isinstance(prompt, str) else str(prompt)
        span_id = f"agent-{uuid.uuid4().hex[:8]}"
        t0 = time.time()

        result = self._agent.run(text, tool_to_call=tool_to_call)
        response = result.get("prompt", "") if isinstance(result, dict) else str(result)

        trace_builder.add_span({
            "span_id": span_id,
            "name": "agent-framework.run",
            "kind": "tool",
            "start_time": _ts_iso(t0),
            "end_time": _ts_iso(time.time()),
            "attributes": {
                "agent.framework": self._framework,
                "agent.tool_to_call": tool_to_call,
                "agent.tools": list(self._tools.keys()),
                "agent.response_len": len(response),
            },
            "status": "ok",
        })
        return response

    def teardown(self) -> None:
        self._agent = None
