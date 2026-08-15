# Synapse-MCP

A local-first [MCP](https://modelcontextprotocol.io) memory server whose recall
works more like a brain than a database: **remembering something reinforces
it, and not using it lets it fade.**

Give Claude (or any MCP-compatible client) persistent memory across
sessions -- without an API key or a single network call. Ranking blends
full-text search, TF-IDF cosine similarity, and that retention/decay model.
The only dependency is `numpy`; there's no model to download and everything
runs fully offline. Every byte lives in one SQLite file on your machine.

```
$ synapse-cli remember "Deploys ship every Thursday via GitHub Actions." --tags process
$ synapse-cli recall "when do we deploy"
[   1] retention=1.00  tags=(process)
       Deploys ship every Thursday via GitHub Actions.
```

## Why not just another key-value memory server?

Most memory MCP servers are append-only: everything you ever write sits at
equal weight forever, and "search" degrades into grepping an ever-growing
pile. Synapse scores every memory with a **retention** value modeled loosely
on the [Ebbinghaus forgetting curve](https://en.wikipedia.org/wiki/Forgetting_curve):

```
retention = exp(-days_since_last_access / (strength * decay_tau_days))
strength  = 1 + access_count * importance
```

- Recalling a memory **reinforces** it -- the same way retrieval practice
  strengthens what you actually use, not just what you once wrote down.
- An untouched memory fades. `recall` ranks results by relevance blended
  with retention, so stale entries quietly stop surfacing.
- Nothing is force-deleted by decay. `consolidate()` only **archives**
  low-retention memories (they stop appearing in `recall`/`list`, but
  still exist and are auditable); `forget()` is the only hard delete, and
  it's always explicit.

## Install

One dependency (`numpy`, for the TF-IDF ranking layer). Clone it, install it,
point your MCP client at it:

```bash
git clone <this-repo>
cd synapse-mcp
pip install -e .
```

**Claude Desktop / Claude Code** -- add to your MCP config
(see [`examples/claude_desktop_config.json`](examples/claude_desktop_config.json)):

```json
{
  "mcpServers": {
    "synapse": {
      "command": "python3",
      "args": ["-m", "synapse_mcp.server"]
    }
  }
}
```

**Try it without any MCP client at all**, via the bundled CLI:

```bash
python3 -m synapse_mcp.cli remember "Prod DB lives in us-east-1." --tags infra
python3 -m synapse_mcp.cli recall "where is the database"
python3 -m synapse_mcp.cli stats
```

See [`examples/cli_walkthrough.md`](examples/cli_walkthrough.md) for a full
transcript showing decay and reinforcement in action.

## Tools

| Tool | Description |
|---|---|
| `remember` | Store a memory, with optional tags and an importance weight (0.1-5.0). |
| `recall` | Search memories, ranked by relevance blended with retention. Reinforces whatever it returns. |
| `list_memories` | List recent active memories, optionally filtered by tag. |
| `forget` | Permanently delete a memory by id. The only hard delete. |
| `consolidate` | Archive memories that have decayed below a retention threshold (default 0.15). |
| `memory_stats` | Active/archived counts, average retention, top tags. |

## How it's built

```
synapse_mcp/
  store.py     # SQLite + FTS5 storage, retention scoring, decay/consolidation
  matching.py  # query widening: stemming + curated synonym/abbreviation expansion
  semantic.py  # TF-IDF cosine similarity ranking layer (the numpy dependency)
  tools.py     # MCP tool schemas + handlers (transport-independent, unit tested directly)
  server.py    # MCP stdio JSON-RPC transport (initialize / tools/list / tools/call)
  cli.py       # Standalone CLI over the same store, for use without an MCP client
tests/
  test_store.py    # retention math, decay, reinforcement, consolidation, blended ranking
  test_matching.py # stemmer + synonym expansion
  test_semantic.py # TF-IDF similarity math
  test_tools.py    # tool dispatch layer
  test_server.py   # end-to-end: spawns the real server subprocess, speaks
                    # actual JSON-RPC over stdio to it
```

44 tests, one runtime dependency (`numpy`), `python -m unittest discover -s tests`.

The end-to-end server test caught two real bugs during development that the
unit tests alone didn't: `for line in sys.stdin` read-ahead buffering caused
the server to sit on a client's request instead of responding (fixed with an
explicit `readline()` loop), and the tokenizer's lack of stemming meant
`recall("deploy")` missed a memory containing "Deploys" (fixed by querying
FTS5 prefixes instead of exact tokens).

## Matching: what it can and can't find

`recall` blends four things so a query doesn't have to hit an exact stored
word or rank purely on how many words happen to overlap:

- **FTS5 prefix search** -- "deploy" finds "Deploys" (the query is a prefix of the stored word).
- **A lightweight suffix-stripping stemmer** -- "rotation" finds "rotate", the
  reverse direction prefix matching can't handle, closed by stemming the
  query down to a shared root.
- **A small curated synonym/abbreviation table** -- "database" finds "DB",
  "credentials" finds "creds". These aren't spelling variants of each other,
  so neither prefix matching nor stemming bridges them; a short, explicit,
  extendable list does (see [`synapse_mcp/matching.py`](synapse_mcp/matching.py)).
- **TF-IDF cosine similarity** -- ranks candidates by how *distinctive* their
  shared vocabulary is, not just how many words overlap. A memory sharing
  "kubernetes" with your query outranks one that only shares "strategy",
  because "strategy" is common across the corpus and "kubernetes" isn't (see
  [`synapse_mcp/semantic.py`](synapse_mcp/semantic.py)). This is the one new
  dependency (`numpy`) -- real vector math, no model weights, nothing to
  download.

What it still won't do: connect two words that are related in *meaning* but
share no stem, aren't in the synonym table, and never co-occur in your notes
-- "budget" won't find "spending", "outage" won't find "downtime". TF-IDF
still needs literal (post-stemming/synonym) vocabulary overlap; cosine
similarity between two documents with zero shared words is exactly zero, no
matter how related the concepts are. Closing that gap for real needs a
trained embeddings model, which needs weights to download, which breaks the
"runs anywhere, fully offline" property this project is built around --
deliberately out of scope here, not overlooked. `tfidf_similarities()` in
`semantic.py` is written narrowly enough that a real embeddings backend
could replace it later without touching `store.py`'s blending logic.

## Known limitations

- Single-writer SQLite: fine for one user's memory bank, not built for
  concurrent multi-client access.
- The synonym table is a fixed, curated list, not general synonym
  understanding -- see above.
- `recall` does a full scan of active memories for the TF-IDF pass on every
  call (recomputed fresh each time, not a persisted index) -- fine at
  personal-notes scale, not built for a huge shared corpus.

## License

MIT
