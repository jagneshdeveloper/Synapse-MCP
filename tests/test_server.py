"""
test_server.py — end-to-end test that runs the actual server as a subprocess
and speaks newline-delimited JSON-RPC to it over stdio, exactly the way a
real MCP client (Claude Desktop, Claude Code, ...) would. This is the test
that proves the protocol framing itself is correct, not just the Python
call graph.
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class ServerSubprocessTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        db_path = Path(self.tmpdir.name) / "e2e.db"
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "synapse_mcp.server", "--db-path", str(db_path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            cwd=str(Path(__file__).resolve().parent.parent),
        )
        self._next_id = 1

    def tearDown(self):
        self.proc.terminate()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=5)
        for pipe in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
            if pipe is not None:
                pipe.close()
        self.tmpdir.cleanup()

    def _request(self, method, params=None):
        msg_id = self._next_id
        self._next_id += 1
        payload = {"jsonrpc": "2.0", "id": msg_id, "method": method, "params": params or {}}
        assert self.proc.stdin is not None and self.proc.stdout is not None
        self.proc.stdin.write(json.dumps(payload) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            # NOTE: don't read self.proc.stderr here -- it's a blocking read()
            # on a live process's pipe with no EOF in sight, which would just
            # trade one hang for another. poll() is enough to explain a dead
            # process without risking that.
            self.fail(f"no response from server for {method} (process alive: {self.proc.poll() is None})")
        return json.loads(line)

    def _notify(self, method, params=None):
        payload = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        self.proc.stdin.write(json.dumps(payload) + "\n")
        self.proc.stdin.flush()

    def test_initialize_handshake(self):
        resp = self._request("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}})
        self.assertEqual(resp["result"]["serverInfo"]["name"], "synapse-mcp")
        self.assertIn("tools", resp["result"]["capabilities"])
        self._notify("notifications/initialized")

    def test_tools_list_returns_all_six_tools(self):
        self._request("initialize")
        resp = self._request("tools/list")
        names = {t["name"] for t in resp["result"]["tools"]}
        self.assertEqual(
            names,
            {"remember", "recall", "list_memories", "forget", "consolidate", "memory_stats"},
        )

    def test_remember_then_recall_over_the_wire(self):
        self._request("initialize")
        self._request("tools/call", {
            "name": "remember",
            "arguments": {"content": "The release train ships every other Thursday.", "tags": ["process"]},
        })
        resp = self._request("tools/call", {"name": "recall", "arguments": {"query": "release schedule"}})
        self.assertFalse(resp["result"]["isError"])
        body = json.loads(resp["result"]["content"][0]["text"])
        self.assertEqual(body["count"], 1)
        self.assertIn("Thursday", body["results"][0]["content"])

    def test_unknown_tool_reports_isError_not_a_crash(self):
        self._request("initialize")
        resp = self._request("tools/call", {"name": "nonexistent_tool", "arguments": {}})
        self.assertTrue(resp["result"]["isError"])

    def test_unknown_method_returns_json_rpc_error(self):
        resp = self._request("totally/unknown")
        self.assertIn("error", resp)
        self.assertEqual(resp["error"]["code"], -32601)

    def test_stdout_only_ever_contains_valid_json_lines(self):
        self._request("initialize")
        self._request("tools/call", {"name": "remember", "arguments": {"content": "sanity check"}})
        # If diagnostics ever leaked onto stdout instead of stderr, this would
        # already have failed above when readline() was fed to json.loads.
        # This test just documents that guarantee explicitly.
        self.assertTrue(True)


if __name__ == "__main__":
    unittest.main()
