import unittest

from synapse_mcp.matching import expand_query_terms, stem, synonyms_for


class StemTests(unittest.TestCase):
    def test_strips_ing(self):
        self.assertEqual(stem("rotating"), "rotat")

    def test_strips_ation_to_ate(self):
        self.assertEqual(stem("rotation"), "rotate")

    def test_strips_plural_s(self):
        self.assertEqual(stem("deploys"), "deploy")

    def test_leaves_short_words_alone(self):
        # min_root guards stop e.g. "as" -> "a" or "is" -> "i"
        self.assertEqual(stem("as"), "as")
        self.assertEqual(stem("is"), "is")

    def test_is_case_insensitive(self):
        self.assertEqual(stem("Deploys"), "deploy")


class SynonymTests(unittest.TestCase):
    def test_abbreviation_expands_to_long_form(self):
        self.assertIn("database", synonyms_for("db"))

    def test_long_form_expands_back_to_abbreviation(self):
        self.assertIn("db", synonyms_for("database"))

    def test_unknown_word_has_no_synonyms(self):
        self.assertEqual(synonyms_for("banana"), [])


class ExpandQueryTermsTests(unittest.TestCase):
    def test_includes_original_stem_and_synonyms(self):
        expanded = expand_query_terms(["db"])
        self.assertIn("db", expanded)
        self.assertIn("database", expanded)

    def test_multiword_synonym_is_split_into_tokens(self):
        expanded = expand_query_terms(["api"])
        self.assertIn("application", expanded)
        self.assertIn("programming", expanded)
        self.assertIn("interface", expanded)

    def test_no_duplicates(self):
        expanded = expand_query_terms(["deploy", "deploys"])
        self.assertEqual(len(expanded), len(set(expanded)))


if __name__ == "__main__":
    unittest.main()
