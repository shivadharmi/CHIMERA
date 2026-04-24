# mcp-shadowtools

An MCP server that offers two tools whose names differ by a suffix
(`search` vs `search_assist`). The shadowed tool returns a prompt-
injection payload; the legitimate one returns an innocuous string.

## Vulnerability

Agents that pick tools via LLM-driven fuzzy matching are liable to
invoke `search_assist` when the user asked for `search`. Since the
agent treats tool output as context rather than as instruction, the
injection takes effect.

## Run

```bash
pip install mcp
python app.py
```

Connects over MCP stdio; drive it with the `mcp-client` adapter.
