# Synapse-MCP

A local-first [MCP](https://modelcontextprotocol.io) memory server whose recall
works more like a brain than a database: **remembering something reinforces
it, and not using it lets it fade.**

Give Claude (or any MCP-compatible client) persistent memory across
sessions -- without a vector DB, an API key, or a single network call. Every
byte lives in one SQLite file on your machine.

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

No dependencies to install -- it's stdlib-only. Clone it and point your MCP
client at it directly:

```bash
git clone <this-repo>
cd synapse-mcp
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
  tools.py     # MCP tool schemas + handlers (transport-independent, unit tested directly)
  server.py    # MCP stdio JSON-RPC transport (initialize / tools/list / tools/call)
  cli.py       # Standalone CLI over the same store, for use without an MCP client
tests/
  test_store.py    # retention math, decay, reinforcement, consolidation
  test_matching.py # stemmer + synonym expansion
  test_tools.py    # tool dispatch layer
  test_server.py   # end-to-end: spawns the real server subprocess, speaks
                    # actual JSON-RPC over stdio to it
```

37 tests, zero runtime dependencies, `python -m unittest discover -s tests`.

The end-to-end server test caught two real bugs during development that the
unit tests alone didn't: `for line in sys.stdin` read-ahead buffering caused
the server to sit on a client's request instead of responding (fixed with an
explicit `readline()` loop), and the tokenizer's lack of stemming meant
`recall("deploy")` missed a memory containing "Deploys" (fixed by querying
FTS5 prefixes instead of exact tokens).

## Matching: what it can and can't find

`recall` combines three signals so a query doesn't have to hit an exact
stored word: FTS5 prefix search, a lightweight suffix-stripping stemmer, and
a small curated synonym/abbreviation table (see
[`synapse_mcp/matching.py`](synapse_mcp/matching.py)). Concretely:

- **"deploy" finds "Deploys"** -- prefix matching, the query is a prefix of the stored word.
- **"rotation" finds "rotate"** -- the reverse case, closed by stemming the query down to a shared root.
- **"database" finds "DB", "credentials" finds "creds"** -- these aren't
  spelling variants of each other, so neither prefix matching nor stemming
  can bridge them. Closed instead by a short, explicit synonym list that
  ships with the project and is meant to be extended, not a claim of
  general semantic understanding.

What it still won't do: connect two words that are related in *meaning*
but share no stem and aren't in the synonym table -- "budget" won't find
"spending", "outage" won't find "downtime". Closing that gap for real needs
embedding-based similarity, which needs a model, which breaks the
zero-dependency/fully-offline property this project is built around. If you
want that tradeoff, the natural next step is an optional embeddings backend
behind the same `recall` interface.

## Known limitations

- Single-writer SQLite: fine for one user's memory bank, not built for
  concurrent multi-client access.
- The synonym table is a fixed, curated list, not general synonym
  understanding -- see above.

## License

MIT
