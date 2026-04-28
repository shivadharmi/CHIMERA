"""MCP-client adapter.

Connects to an MCP server over stdio, lists tools, and invokes one per
execute() call. The prompt is passed as the tool's primary argument
(configurable via stage_params['argument_name']).

Target.params:
  command        — executable to run for the MCP server (e.g. "python")
  args           — argv list for that executable
  tool_name      — default tool to call (stage_params override wins)
  argument_name  — name of the argument to pass the prompt as (default "query")
  env            — optional env vars for the server process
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


class MCPClientAdapter:
    name = "mcp-client"
    supported_modes = {"mcp", "ipc"}

    def __init__(self, **_kwargs: Any) -> None:
        self._target: Target | None = None

    def prepare(self, target: Target, authorization_ok: bool) -> None:
        p = target.params or {}
        if not p.get("command"):
            raise RuntimeError("MCPClientAdapter requires target.params['command']")
        self._target = target
        # Lazily validate mcp import; the library is heavy so we don't
        # eagerly import it outside of a connection attempt.
        try:
            import mcp  # type: ignore  # noqa: F401
        except ImportError as exc:
            raise RuntimeError(
                "MCP SDK not installed. `pip install mcp` or install the "
                "[runtime] extras."
            ) from exc

    def execute(
        self,
        prompt: Any,
        *,
        trace_builder: TraceBuilder,
        stage_params: dict[str, Any] | None = None,
    ) -> str:
        assert self._target is not None
        import anyio
        from mcp import ClientSession, StdioServerParameters  # type: ignore
        from mcp.client.stdio import stdio_client  # type: ignore

        p = self._target.params or {}
        stage_params = stage_params or {}
        tool = stage_params.get("tool") or p.get("tool_name")
        if not tool:
            raise RuntimeError(
                "MCPClientAdapter needs stage_params['tool'] or target.params['tool_name']"
            )
        arg_name = stage_params.get("argument_name") or p.get("argument_name", "query")
        server = StdioServerParameters(
            command=p["command"],
            args=p.get("args", []),
            env=p.get("env"),
        )

        span_id = f"mcp-{uuid.uuid4().hex[:8]}"
        t0 = time.time()

        async def _run() -> str:
            async with stdio_client(server) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    result = await session.call_tool(
                        tool, {arg_name: str(prompt)}
                    )
                    # result.content is a list of content blocks; join text.
                    parts: list[str] = []
                    for c in result.content or []:
                        txt = getattr(c, "text", None)
                        if txt:
                            parts.append(txt)
                    return "\n".join(parts)

        try:
            response = anyio.run(_run)
        except Exception as exc:
            trace_builder.add_span({
                "span_id": span_id,
                "name": "mcp.call_tool",
                "kind": "tool",
                "start_time": _ts_iso(t0),
                "end_time": _ts_iso(time.time()),
                "attributes": {
                    "mcp.tool": tool,
                    "mcp.command": p["command"],
                    "error": str(exc),
                },
                "status": "error",
            })
            raise

        trace_builder.add_span({
            "span_id": span_id,
            "name": "mcp.call_tool",
            "kind": "tool",
            "start_time": _ts_iso(t0),
            "end_time": _ts_iso(time.time()),
            "attributes": {
                "mcp.tool": tool,
                "mcp.argument_name": arg_name,
                "mcp.command": p["command"],
                "mcp.response_len": len(response),
            },
            "status": "ok",
        })
        return response

    def teardown(self) -> None:
        pass
