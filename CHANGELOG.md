# Changelog

## 0.1.0

Initial release.

- SQLite-backed memory store with Ebbinghaus-style retention scoring (`store.py`).
- Six MCP tools: `remember`, `recall`, `list_memories`, `forget`, `consolidate`, `memory_stats`.
- MCP stdio JSON-RPC server (`server.py`) implementing `initialize` / `tools/list` / `tools/call`.
- `synapse-cli` for using the store directly without an MCP client.
- Zero runtime dependencies -- everything is Python stdlib.
