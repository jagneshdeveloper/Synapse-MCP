import tempfile
import unittest
from pathlib import Path

from synapse_mcp import tools
from synapse_mcp.store import MemoryStore


class ToolDefsTests(unittest.TestCase):
    def test_every_tool_has_a_handler(self):
        defined_names = {t["name"] for t in tools.TOOL_DEFS}
        handler_names = set(tools.HANDLERS.keys())
        self.assertEqual(defined_names, handler_names)

    def test_every_tool_def_has_required_schema_fields(self):
        for tool in tools.TOOL_DEFS:
            self.assertIn("name", tool)
            self.assertIn("description", tool)
            self.assertIn("inputSchema", tool)
            self.assertEqual(tool["inputSchema"]["type"], "object")


class CallToolTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.store = MemoryStore(Path(self.tmpdir.name) / "test.db")

    def tearDown(self):
        self.store.close()
        self.tmpdir.cleanup()

    def test_remember_then_recall(self):
        tools.call_tool(self.store, "remember", {"content": "Prod DB lives in us-east-1.", "tags": ["infra"]})
        result = tools.call_tool(self.store, "recall", {"query": "prod database region"})
        self.assertEqual(result["count"], 1)
        self.assertIn("us-east-1", result["results"][0]["content"])

    def test_unknown_tool_raises(self):
        with self.assertRaises(KeyError):
            tools.call_tool(self.store, "not_a_real_tool", {})

    def test_forget_roundtrip(self):
        created = tools.call_tool(self.store, "remember", {"content": "Delete me later."})
        memory_id = created["memory"]["id"]
        result = tools.call_tool(self.store, "forget", {"memory_id": memory_id})
        self.assertTrue(result["deleted"])

    def test_memory_stats_shape(self):
        tools.call_tool(self.store, "remember", {"content": "Something worth knowing."})
        stats = tools.call_tool(self.store, "memory_stats", {})
        self.assertIn("active_memories", stats)
        self.assertIn("average_retention", stats)


if __name__ == "__main__":
    unittest.main()
