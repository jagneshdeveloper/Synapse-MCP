# Changelog

## Unreleased

- `semantic.py`: TF-IDF + cosine similarity ranking layer, blended into
  `recall()` alongside FTS relevance and retention. First (and only)
  runtime dependency: `numpy`. Improves ranking precision when queries
  share only common words with irrelevant memories but a distinctive word
  with the relevant one -- does not add true semantic/synonym understanding
  (still needs literal post-stemming vocabulary overlap). See README's
  "Matching: what it can and can't find" for the honest boundary.

- `matching.py`: lightweight suffix-stripping stemmer + curated synonym/abbreviation
  table, blended into `recall()`'s FTS5 query. Closes the two gaps called out
  in 0.1.0's Known Limitations ("database" now finds "DB", "rotation" now
  finds "rotate"). Does not add real semantic/embedding-based search --
  see README's "Matching: what it can and can't find".

## 0.1.0

Initial release.

- SQLite-backed memory store with Ebbinghaus-style retention scoring (`store.py`).
- Six MCP tools: `remember`, `recall`, `list_memories`, `forget`, `consolidate`, `memory_stats`.
- MCP stdio JSON-RPC server (`server.py`) implementing `initialize` / `tools/list` / `tools/call`.
- `synapse-cli` for using the store directly without an MCP client.
- Zero runtime dependencies -- everything is Python stdlib.
