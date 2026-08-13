"""
tools.py — MCP tool schemas and handlers, kept independent of the JSON-RPC
transport so they can be unit tested without simulating stdio at all.

Each entry in TOOL_DEFS is the exact `Tool` object the MCP `tools/list`
response returns. Each handler takes a MemoryStore and a plain dict of
arguments (already validated by the client against the inputSchema) and
returns a JSON-serializable result.
"""

from __future__ import annotations

from typing import Callable

from .store import MemoryStore

TOOL_DEFS = [
    {
        "name": "remember",
        "description": (
            "Store a new memory. Use for durable facts, decisions, or context "
            "worth recalling in future sessions -- not for scratch output."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "content": {"type": "string", "description": "The information to remember."},
                "tags": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional labels for later filtering, e.g. ['billing', 'api'].",
                },
                "importance": {
                    "type": "number",
                    "description": "0.1-5.0, default 1.0. Higher importance decays slower.",
                },
            },
            "required": ["content"],
        },
    },
    {
        "name": "recall",
        "description": (
            "Search memories by meaning/keywords, ranked by relevance blended with "
            "how well-retained each memory currently is. Recalling a memory "
            "reinforces it, slowing its future decay."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {"type": "integer", "description": "Default 5."},
            },
            "required": ["query"],
        },
    },
    {
        "name": "list_memories",
        "description": "List recent active memories, optionally filtered by tag.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "tag": {"type": "string"},
                "limit": {"type": "integer", "description": "Default 50."},
            },
        },
    },
    {
        "name": "forget",
        "description": "Permanently delete a memory by id. This is the only hard delete in Synapse.",
        "inputSchema": {
            "type": "object",
            "properties": {"memory_id": {"type": "integer"}},
            "required": ["memory_id"],
        },
    },
    {
        "name": "consolidate",
        "description": (
            "Run memory decay maintenance: archive memories whose retention has "
            "faded below the threshold (default 0.15). Archived memories stop "
            "appearing in recall/list but are not deleted. Returns what was archived."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"threshold": {"type": "number", "description": "Default 0.15."}},
        },
    },
    {
        "name": "memory_stats",
        "description": "Summary stats: active/archived counts, average retention, top tags.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _handle_remember(store: MemoryStore, args: dict) -> dict:
    mem = store.remember(
        content=args["content"],
        tags=args.get("tags") or [],
        importance=float(args.get("importance", 1.0)),
    )
    return {"memory": mem.to_dict()}


def _handle_recall(store: MemoryStore, args: dict) -> dict:
    results = store.recall(query=args["query"], limit=int(args.get("limit", 5)))
    return {"results": [m.to_dict() for m in results], "count": len(results)}


def _handle_list_memories(store: MemoryStore, args: dict) -> dict:
    results = store.list_memories(tag=args.get("tag"), limit=int(args.get("limit", 50)))
    return {"memories": [m.to_dict() for m in results], "count": len(results)}


def _handle_forget(store: MemoryStore, args: dict) -> dict:
    ok = store.forget(int(args["memory_id"]))
    return {"deleted": ok}


def _handle_consolidate(store: MemoryStore, args: dict) -> dict:
    archived = store.consolidate(threshold=float(args.get("threshold", 0.15)))
    return {"archived": [m.to_dict() for m in archived], "count": len(archived)}


def _handle_memory_stats(store: MemoryStore, args: dict) -> dict:
    return store.stats()


HANDLERS: dict[str, Callable[[MemoryStore, dict], dict]] = {
    "remember": _handle_remember,
    "recall": _handle_recall,
    "list_memories": _handle_list_memories,
    "forget": _handle_forget,
    "consolidate": _handle_consolidate,
    "memory_stats": _handle_memory_stats,
}


def call_tool(store: MemoryStore, name: str, arguments: dict | None) -> dict:
    if name not in HANDLERS:
        raise KeyError(f"unknown tool: {name}")
    return HANDLERS[name](store, arguments or {})
