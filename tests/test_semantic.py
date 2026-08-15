import unittest

from synapse_mcp.semantic import tfidf_similarities


class TfidfSimilarityTests(unittest.TestCase):
    def test_empty_corpus_returns_empty(self):
        self.assertEqual(tfidf_similarities("anything", []), {})

    def test_empty_query_returns_empty(self):
        docs = [(1, "some content here")]
        self.assertEqual(tfidf_similarities("   ", docs), {})

    def test_exact_word_overlap_scores_positive(self):
        docs = [(1, "Kubernetes rollout strategy for the payments service.")]
        scores = tfidf_similarities("kubernetes rollout", docs)
        self.assertIn(1, scores)
        self.assertGreater(scores[1], 0.0)

    def test_no_shared_vocabulary_scores_zero(self):
        docs = [(1, "Coffee machine on the third floor is broken.")]
        scores = tfidf_similarities("kubernetes rollout strategy", docs)
        self.assertEqual(scores, {})

    def test_distinctive_term_outranks_common_term_match(self):
        # Both documents share "strategy" with the query, but only one
        # shares the distinctive term "kubernetes". Since "strategy" also
        # appears in a THIRD unrelated doc (making it common across the
        # corpus), idf should push the kubernetes doc's score higher.
        docs = [
            (1, "Kubernetes rollout strategy for the payments service."),
            (2, "Our hiring strategy for next quarter."),
            (3, "Marketing strategy review notes."),
        ]
        scores = tfidf_similarities("kubernetes strategy", docs)
        self.assertIn(1, scores)
        self.assertIn(2, scores)
        self.assertGreater(scores[1], scores[2])

    def test_uses_same_stemming_as_matching_module(self):
        # "Deploys" (stored) vs "deploying" (query) only line up because
        # tokenization here stems through matching.stem(), same as recall().
        docs = [(1, "Deploys ship every Thursday.")]
        scores = tfidf_similarities("deploying schedule", docs)
        self.assertIn(1, scores)


if __name__ == "__main__":
    unittest.main()
