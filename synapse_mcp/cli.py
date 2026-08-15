"""
cli.py — a plain command-line interface over the same store/tools used by
the MCP server. Useful for trying Synapse out, scripting it, or debugging
retention behavior without wiring up an MCP client at all.

    synapse-cli remember "Deploys ship Thursdays" --tags process --importance 1.5
    synapse-cli recall "when do we deploy"
    synapse-cli list --tag process
    synapse-cli consolidate --threshold 0.15
    synapse-cli stats
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Optional

from .store import DEFAULT_DB_PATH, MemoryStore


def _print_memory(mem_dict: dict) -> None:
    tags = ", ".join(mem_dict["tags"]) or "-"
    print(f"[{mem_dict['id']:>4}] retention={mem_dict['retention']:.2f}  tags=({tags})")
    print(f"       {mem_dict['content']}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="synapse-cli", description="Talk to a Synapse memory store directly.")
    parser.add_argument("--db-path", default=str(DEFAULT_DB_PATH))
    parser.add_argument("--decay-tau-days", type=float, default=7.0)
    parser.add_argument("--json", action="store_true", help="Print raw JSON instead of formatted text.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_remember = sub.add_parser("remember", help="Store a new memory.")
    p_remember.add_argument("content")
    p_remember.add_argument("--tags", nargs="*", default=[])
    p_remember.add_argument("--importance", type=float, default=1.0)

    p_recall = sub.add_parser("recall", help="Search memories, ranked by relevance + retention.")
    p_recall.add_argument("query")
    p_recall.add_argument("--limit", type=int, default=5)

    p_list = sub.add_parser("list", help="List recent active memories.")
    p_list.add_argument("--tag", default=None)
    p_list.add_argument("--limit", type=int, default=50)
    p_list.add_argument("--include-archived", action="store_true")

    p_forget = sub.add_parser("forget", help="Permanently delete a memory by id.")
    p_forget.add_argument("memory_id", type=int)

    p_consolidate = sub.add_parser("consolidate", help="Archive memories that have decayed below the threshold.")
    p_consolidate.add_argument("--threshold", type=float, default=0.15)

    sub.add_parser("stats", help="Show aggregate stats about the memory store.")

    return parser


def main(argv: Optional[list[str]] = None) -> None:
    args = build_parser().parse_args(argv)
    store = MemoryStore(args.db_path, tau_days=args.decay_tau_days)
    try:
        if args.command == "remember":
            mem = store.remember(args.content, tags=args.tags, importance=args.importance)
            print(json.dumps(mem.to_dict(), indent=2)) if args.json else _print_memory(mem.to_dict())

        elif args.command == "recall":
            results = store.recall(args.query, limit=args.limit)
            if args.json:
                print(json.dumps([m.to_dict() for m in results], indent=2))
            elif not results:
                print("No matching memories.")
            else:
                for m in results:
                    _print_memory(m.to_dict())

        elif args.command == "list":
            results = store.list_memories(tag=args.tag, limit=args.limit, include_archived=args.include_archived)
            if args.json:
                print(json.dumps([m.to_dict() for m in results], indent=2))
            elif not results:
                print("No memories yet.")
            else:
                for m in results:
                    _print_memory(m.to_dict())

        elif args.command == "forget":
            ok = store.forget(args.memory_id)
            print(json.dumps({"deleted": ok}) if args.json else ("Deleted." if ok else "No such memory id."))

        elif args.command == "consolidate":
            archived = store.consolidate(threshold=args.threshold)
            if args.json:
                print(json.dumps([m.to_dict() for m in archived], indent=2))
            elif not archived:
                print("Nothing below the threshold -- nothing archived.")
            else:
                print(f"Archived {len(archived)} memor{'y' if len(archived) == 1 else 'ies'}:")
                for m in archived:
                    _print_memory(m.to_dict())

        elif args.command == "stats":
            stats = store.stats()
            if args.json:
                print(json.dumps(stats, indent=2))
            else:
                print(f"Active memories:   {stats['active_memories']}")
                print(f"Archived memories: {stats['archived_memories']}")
                print(f"Average retention: {stats['average_retention']:.2f}")
                if stats["top_tags"]:
                    tags_str = ", ".join(f"{t} ({c})" for t, c in stats["top_tags"])
                    print(f"Top tags:          {tags_str}")
    finally:
        store.close()


if __name__ == "__main__":
    sys.exit(main() or 0)
