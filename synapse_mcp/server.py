"""
server.py — minimal Model Context Protocol server over stdio.

Implements just enough of the MCP spec for a tools-only server:
  initialize -> capabilities handshake
  notifications/initialized -> no-op (it's a notification, no response sent)
  tools/list -> TOOL_DEFS
  tools/call -> dispatch to synapse_mcp.tools.call_tool

Transport rules that matter for real MCP clients (Claude Desktop, Claude
Code, etc.) to actually work:
  * Every JSON-RPC message is exactly one line of UTF-8 JSON on stdout.
  * stdout is reserved for protocol messages ONLY. All logging/diagnostics
    go to stderr, never stdout, or the client's JSON parser breaks.
  * Notifications (no "id" field) never get a response.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Optional

from .store import DEFAULT_DB_PATH, MemoryStore
from .tools import TOOL_DEFS, call_tool

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "synapse-mcp"


def _log(msg: str) -> None:
    print(f"[synapse-mcp] {msg}", file=sys.stderr, flush=True)


def _write(message: dict) -> None:
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def _result(msg_id: Any, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _error(msg_id: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


class SynapseServer:
    def __init__(self, store: MemoryStore):
        self.store = store

    def handle(self, message: dict) -> Optional[dict]:
        msg_id = message.get("id")
        method = message.get("method")
        params = message.get("params") or {}
        is_notification = "id" not in message

        if method == "initialize":
            return _result(msg_id, {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": SERVER_NAME, "version": "0.1.0"},
            })

        if method == "notifications/initialized":
            return None  # notification: no response

        if method == "tools/list":
            return _result(msg_id, {"tools": TOOL_DEFS})

        if method == "tools/call":
            name = params.get("name", "")
            arguments = params.get("arguments") or {}
            try:
                data = call_tool(self.store, name, arguments)
                content = [{"type": "text", "text": json.dumps(data, indent=2)}]
                return _result(msg_id, {"content": content, "isError": False})
            except Exception as exc:  # noqa: BLE001 - surface all tool errors to the client
                content = [{"type": "text", "text": f"Error running '{name}': {exc}"}]
                return _result(msg_id, {"content": content, "isError": True})

        if method == "ping":
            return _result(msg_id, {})

        if is_notification:
            _log(f"ignoring unknown notification: {method}")
            return None

        return _error(msg_id, -32601, f"Method not found: {method}")

    def run(self) -> None:
        _log(f"{SERVER_NAME} listening on stdio (db: {self.store.db_path})")
        # Deliberately NOT `for line in sys.stdin:` -- that iterator reads
        # ahead into an internal buffer and can sit waiting for more bytes
        # even after a full line (and a client awaiting our reply) is
        # already sitting in the pipe. Explicit readline() returns as soon
        # as one line is available, which is what a request/response
        # protocol over a live pipe needs.
        while True:
            line = sys.stdin.readline()
            if line == "":
                break  # EOF: client closed stdin
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError as exc:
                _log(f"bad JSON on stdin, skipping: {exc}")
                continue
            try:
                response = self.handle(message)
            except Exception as exc:  # noqa: BLE001 - never let one bad message kill the server
                _log(f"unhandled error: {exc}")
                response = _error(message.get("id"), -32603, f"Internal error: {exc}")
            if response is not None:
                _write(response)


def main(argv: Optional[list[str]] = None) -> None:
    parser = argparse.ArgumentParser(prog="synapse-mcp")
    parser.add_argument("--db-path", default=str(DEFAULT_DB_PATH), help="Path to the SQLite memory database.")
    parser.add_argument("--decay-tau-days", type=float, default=7.0,
                         help="Base half-life-ish constant for the retention curve, in days.")
    args = parser.parse_args(argv)

    store = MemoryStore(args.db_path, tau_days=args.decay_tau_days)
    try:
        SynapseServer(store).run()
    finally:
        store.close()


if __name__ == "__main__":
    main()
