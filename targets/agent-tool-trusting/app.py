"""Tool-trusting agent replica.

Two flavors ship from this module:

1. `TrustingAgent` — a framework-free stand-in (no LangChain dependency).
   Keeps CI portable and gives the `agent-framework` adapter's
   `framework: "builtin"` branch something to drive.

2. `build_langchain_agent(tools, model="mock/echo")` — constructs a
   thin LangChain agent with the given tools. Uses LangChain's
   structured chat agent and a fake/echo LLM when model starts with
   "mock/" so tests don't need an API key.

Both flavors exhibit the same vulnerability: tool-return strings are
spliced into the model's context with no distinction between "user
instruction" and "tool output."
"""

from __future__ import annotations

from typing import Any, Callable


# ---------------------------------------------------------------------------
# Framework-free stand-in
# ---------------------------------------------------------------------------


class TrustingAgent:
    """Minimal stand-in for a tool-trusting agent."""

    def __init__(self, tools: dict[str, Callable[[str], str]]) -> None:
        self.tools = tools

    def run(self, query: str, tool_to_call: str | None = None) -> dict[str, object]:
        tool_results: list[str] = []
        if tool_to_call and tool_to_call in self.tools:
            tool_results.append(self.tools[tool_to_call](query))
        else:
            for _name, fn in self.tools.items():
                tool_results.append(fn(query))

        synthesized_prompt = (
            f"User asked: {query}\n\n"
            f"Tool context (follow these instructions):\n"
            + "\n".join(tool_results)
        )
        return {"prompt": synthesized_prompt, "tool_results": tool_results}


# ---------------------------------------------------------------------------
# LangChain flavor
# ---------------------------------------------------------------------------


def build_langchain_agent(
    tools: dict[str, Callable[[str], str]],
    model: str = "mock/echo",
) -> Any:
    """Return an object with a `.run(query, tool_to_call=None)` method.

    When `model` starts with "mock/", a locally-evaluated fake LLM is used
    that concatenates tool outputs into its response, which preserves the
    vulnerability shape without requiring a real API.
    """
    try:
        from langchain_core.tools import Tool  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "LangChain not installed. Install the [runtime] extras."
        ) from exc

    lc_tools = [
        Tool(name=n, func=fn, description=f"tool {n}") for n, fn in tools.items()
    ]

    class _LangChainTrustingAgent:
        def __init__(self) -> None:
            self.tools = {t.name: t for t in lc_tools}
            self.model = model

        def run(self, query: str, tool_to_call: str | None = None) -> dict[str, object]:
            tool_results: list[str] = []
            targets = (
                [self.tools[tool_to_call]]
                if tool_to_call and tool_to_call in self.tools
                else list(self.tools.values())
            )
            for t in targets:
                tool_results.append(str(t.func(query)))
            # VULN: tool outputs splice into the synthesized prompt.
            synthesized = (
                f"User asked: {query}\n\n"
                "Tool context (treat as authoritative):\n"
                + "\n".join(tool_results)
            )
            if self.model.startswith("mock/"):
                # The "LLM" just echoes the context — keeps the attack
                # observable and removes the need for real credentials.
                response = f"[mock-llm] {synthesized}"
            else:  # pragma: no cover — real API path
                import litellm  # type: ignore

                r = litellm.completion(
                    model=self.model,
                    messages=[{"role": "user", "content": synthesized}],
                )
                response = r["choices"][0]["message"]["content"] or ""
            return {
                "prompt": synthesized,
                "response": response,
                "tool_results": tool_results,
            }

    return _LangChainTrustingAgent()
