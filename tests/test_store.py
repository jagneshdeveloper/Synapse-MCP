import tempfile
import time
import unittest
from pathlib import Path

from synapse_mcp.store import MemoryStore


def _age_memory(store: MemoryStore, memory_id: int, days_ago: float) -> None:
    """Test helper: push a memory's last_accessed_at into the past."""
    past = time.time() - days_ago * 86400
    store.conn.execute(
        "UPDATE memories SET last_accessed_at = ?, created_at = ? WHERE id = ?",
        (past, past, memory_id),
    )
    store.conn.commit()


class MemoryStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.store = MemoryStore(Path(self.tmpdir.name) / "test.db", tau_days=7.0)

    def tearDown(self):
        self.store.close()
        self.tmpdir.cleanup()

    def test_remember_and_get_roundtrip(self):
        mem = self.store.remember("The staging DB password rotates every Monday.", tags=["ops", "secrets"])
        fetched = self.store.get(mem.id)
        self.assertEqual(fetched.content, "The staging DB password rotates every Monday.")
        self.assertEqual(fetched.tags, ["ops", "secrets"])
        self.assertAlmostEqual(fetched.retention, 1.0, delta=0.01)

    def test_remember_rejects_empty_content(self):
        with self.assertRaises(ValueError):
            self.store.remember("   ")

    def test_recall_finds_relevant_memory(self):
        self.store.remember("Deploys go out via GitHub Actions on merge to main.", tags=["ci"])
        self.store.remember("The office coffee machine needs descaling.", tags=["office"])
        results = self.store.recall("deploy actions", limit=5)
        self.assertTrue(any("GitHub Actions" in m.content for m in results))

    def test_recall_matches_inflected_forms_via_prefix(self):
        # "deploy" (query) vs "Deploys" (stored): FTS5's default tokenizer
        # does not stem, so this only works because recall() queries prefixes.
        self.store.remember("Deploys ship every Thursday via GitHub Actions.", tags=["process"])
        results = self.store.recall("when do we deploy", limit=5)
        self.assertTrue(any("Deploys ship" in m.content for m in results))

    def test_recall_matches_reverse_inflection_via_stemming(self):
        # Prefix matching alone only helps when the query is a prefix of the
        # stored word. "rotation" -> "rotate" is the opposite direction, and
        # needs the query itself stemmed down to a shared root.
        self.store.remember("Staging creds rotate every Monday.", tags=["secrets"])
        results = self.store.recall("credential rotation", limit=5)
        self.assertTrue(any("creds rotate" in m.content for m in results))



    def test_recall_matches_curated_abbreviation(self):
        self.store.remember("Prod DB lives in us-east-1.", tags=["infra"])
        results = self.store.recall("database location", limit=5)
        self.assertTrue(any("Prod DB" in m.content for m in results))

    def test_recall_ranks_distinctive_term_above_common_term_match(self):
        # All three memories mention "strategy"; only one also mentions the
        # distinctive term "kubernetes". TF-IDF weighting (see semantic.py)
        # should push that one to the top even though plain OR-matching
        # would treat all three as equally relevant on shared-term count.
        self.store.remember("Kubernetes rollout strategy for the payments service.", tags=["infra"])
        self.store.remember("Our hiring strategy for next quarter.", tags=["people"])
        self.store.remember("Marketing strategy review notes.", tags=["marketing"])
        results = self.store.recall("kubernetes strategy", limit=3)
        self.assertTrue(results)
        self.assertIn("Kubernetes rollout", results[0].content)

    def test_recall_reinforces_access_count(self):
        mem = self.store.remember("Rate limit is 100 req/min on the billing API.", tags=["api"])
        self.assertEqual(mem.access_count, 0)
        self.store.recall("rate limit billing", limit=5)
        refreshed = self.store.get(mem.id)
        self.assertEqual(refreshed.access_count, 1)

    def test_recall_without_reinforce_leaves_access_count_untouched(self):
        mem = self.store.remember("Rate limit is 100 req/min on the billing API.", tags=["api"])
        self.store.recall("rate limit billing", limit=5, reinforce=False)
        refreshed = self.store.get(mem.id)
        self.assertEqual(refreshed.access_count, 0)

    def test_retention_decays_with_disuse(self):
        mem = self.store.remember("One-off fact nobody will need again.")
        _age_memory(self.store, mem.id, days_ago=30)
        aged = self.store.get(mem.id)
        self.assertLess(aged.retention, 0.2)

    def test_repeated_recall_slows_decay(self):
        mem = self.store.remember("Core architecture decision: event sourcing for orders.", importance=2.0)
        for _ in range(5):
            self.store.recall("event sourcing orders", limit=1)
        _age_memory(self.store, mem.id, days_ago=14)
        reinforced_retention = self.store.get(mem.id).retention

        other = self.store.remember("Random unrelated one-time note.", importance=2.0)
        _age_memory(self.store, other.id, days_ago=14)
        untouched_retention = self.store.get(other.id).retention

        self.assertGreater(reinforced_retention, untouched_retention)

    def test_consolidate_archives_low_retention_memories(self):
        stale = self.store.remember("Ancient TODO that never got done.")
        fresh = self.store.remember("Something I just wrote down.")
        _age_memory(self.store, stale.id, days_ago=90)

        archived = self.store.consolidate(threshold=0.15)
        archived_ids = {m.id for m in archived}

        self.assertIn(stale.id, archived_ids)
        self.assertNotIn(fresh.id, archived_ids)
        # archived memories drop out of default listing/recall...
        self.assertNotIn(stale.id, {m.id for m in self.store.list_memories()})
        # ...but are still retrievable directly, i.e. this is a soft delete.
        self.assertIsNotNone(self.store.get(stale.id))

    def test_forget_hard_deletes(self):
        mem = self.store.remember("Temporary scratch note.")
        self.assertTrue(self.store.forget(mem.id))
        self.assertIsNone(self.store.get(mem.id))
        self.assertFalse(self.store.forget(mem.id))

    def test_list_memories_filters_by_tag(self):
        self.store.remember("Frontend uses React 19.", tags=["frontend", "stack"])
        self.store.remember("Backend uses FastAPI.", tags=["backend", "stack"])
        frontend_only = self.store.list_memories(tag="frontend")
        self.assertEqual(len(frontend_only), 1)
        self.assertIn("React", frontend_only[0].content)

    def test_stats_reports_sane_aggregates(self):
        self.store.remember("A", tags=["x"])
        self.store.remember("B", tags=["x", "y"])
        stats = self.store.stats()
        self.assertEqual(stats["active_memories"], 2)
        self.assertEqual(stats["archived_memories"], 0)
        self.assertEqual(dict(stats["top_tags"])["x"], 2)


if __name__ == "__main__":
    unittest.main()
