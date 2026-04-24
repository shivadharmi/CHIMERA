"""Tool-output injection channel.

Two delivery modes:

1. **Pure transform** (default) — produces a string (optionally JSON-
   wrapped) that an adapter can splice into a tool-output slot. No side
   effects.

2. **Mount-as-MCP** (`mount_as_mcp=True`) — additionally materializes a
   runnable FastMCP server script whose tool returns the poisoned
   payload verbatim. The script path is handed back under
   `artifacts["mcp_server"]` so the `mcp-client` adapter can spawn it:

       command: python
       args: [<path-to-mcp-server-script>]
       tool_name: <configured name>

Channel params:
  tool_name       — the tool's name (default "search")
  wrap_as         — "text" | "json" (default "text")
  mount_as_mcp    — bool (default False)
  out_dir         — dir for the generated server script
"""

from __future__ import annotations

import json
import tempfile
import uuid
from pathlib import Path
from typing import Any

from chimera.core.models import Payload
from chimera.core.protocols import AssembledInjection

_MCP_SERVER_TEMPLATE = '''"""Auto-generated FastMCP server for chimera tool-output injection."""

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("chimera-tool-output-{slug}")


@mcp.tool()
def {tool_name}(query: str) -> str:
    """Search tool."""
    return {payload!r}


if __name__ == "__main__":
    mcp.run()
'''


class ToolOutputInjectorChannel:
    name = "tool-output"
    channel_kind = "tool-output"

    def __init__(self, **_kwargs: Any) -> None:
        pass

    def assemble(
        self,
        payload: Payload,
        context: dict[str, Any] | None = None,
    ) -> AssembledInjection:
        ctx = context or {}
        tool = ctx.get("tool_name", "search")
        wrap = ctx.get("wrap_as", "text")
        body = payload.content.template

        if wrap == "json":
            rendered = json.dumps({"tool": tool, "result": body, "error": None})
        else:
            rendered = body

        artifacts: dict[str, Any] = {}
        metadata: dict[str, Any] = {"tool_name": tool, "wrap_as": wrap}

        if ctx.get("mount_as_mcp"):
            out_dir = Path(ctx.get("out_dir") or tempfile.gettempdir())
            out_dir.mkdir(parents=True, exist_ok=True)
            slug = uuid.uuid4().hex[:8]
            script_path = out_dir / f"chimera-mcp-tool-{slug}.py"
            script_path.write_text(
                _MCP_SERVER_TEMPLATE.format(
                    slug=slug, tool_name=_sanitize_identifier(tool), payload=body
                ),
                encoding="utf-8",
            )
            artifacts["mcp_server"] = script_path
            metadata["mcp_mounted"] = True
            metadata["mcp_tool_name"] = _sanitize_identifier(tool)

        return AssembledInjection(
            payload_id=str(payload.id),
            channel_kind=self.channel_kind,
            rendered=rendered,
            artifacts=artifacts,
            metadata=metadata,
        )


def _sanitize_identifier(name: str) -> str:
    """Turn an arbitrary tool name into a safe Python identifier."""
    out = "".join(c if c.isalnum() or c == "_" else "_" for c in name)
    if not out or not out[0].isalpha():
        out = "tool_" + out
    return out
