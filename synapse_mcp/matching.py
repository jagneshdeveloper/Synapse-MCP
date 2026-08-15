"""
matching.py — query-side widening for recall(), kept as its own module so
the two techniques it combines stay easy to reason about (and test)
independently:

1. A lightweight suffix-stripping stemmer. FTS5 prefix queries already
   handle "deploy" finding "Deploys" (query is a prefix of the stored
   word), but not the reverse: "rotation" finding "rotate" needs the
   *query* trimmed down to a shared root. This is NOT a real Porter
   stemmer -- just enough common suffix rules to close that gap without
   pulling in a dependency for it.

2. A small curated synonym/abbreviation table. No amount of stemming
   connects "DB" to "database" or "creds" to "credentials" -- those aren't
   morphological variants, they're different words for the same thing.
   Stemming and n-grams can't bridge that; only a lexicon can. This is
   intentionally a short, explicit, editable list -- not a claim of
   general semantic understanding. See README's Known Limitations.
"""

from __future__ import annotations

_SUFFIX_RULES: list[tuple[str, str, int]] = [
    # (suffix, replacement, min_root_length) -- longest suffixes first so
    # e.g. "ational" is tried before the shorter "ing"/"ed"/"s" rules.
    ("ational", "ate", 3),
    ("ization", "ize", 3),
    ("ation", "ate", 3),
    ("ing", "", 3),
    ("edly", "e", 3),
    ("ed", "", 3),
    ("ies", "y", 2),
    ("es", "", 3),
    ("s", "", 4),
]


def stem(word: str) -> str:
    """Reduce a word to a rough root by stripping one common suffix.

    Deliberately conservative: it only ever strips, never rewrites beyond
    the fixed replacement table above, and refuses to shrink a word below
    a few characters so it doesn't collapse unrelated short words together.
    """
    lower = word.lower()
    for suffix, replacement, min_root in _SUFFIX_RULES:
        if lower.endswith(suffix) and len(lower) - len(suffix) >= min_root:
            return lower[: -len(suffix)] + replacement
    return lower


# Curated, bidirectional-by-construction: each key expands to its values,
# and each value also expands back to the key (see _build_reverse below).
# This is a starter list, not an exhaustive one -- add whatever abbreviations
# come up in your own notes.
_SYNONYMS: dict[str, list[str]] = {
    "db": ["database"],
    "creds": ["credentials", "credential"],
    "config": ["configuration", "configs"],
    "auth": ["authentication", "authorization"],
    "repo": ["repository"],
    "prod": ["production"],
    "dev": ["development"],
    "env": ["environment"],
    "env var": ["environment variable"],
    "api": ["application programming interface"],
    "ci": ["continuous integration"],
    "cd": ["continuous deployment", "continuous delivery"],
    "k8s": ["kubernetes"],
    "ux": ["user experience"],
    "ui": ["user interface"],
}


def _build_reverse(table: dict[str, list[str]]) -> dict[str, list[str]]:
    reverse: dict[str, list[str]] = {}
    for short, longs in table.items():
        for long_form in longs:
            reverse.setdefault(long_form, []).append(short)
    return reverse


_REVERSE_SYNONYMS = _build_reverse(_SYNONYMS)


def synonyms_for(term: str) -> list[str]:
    """All known alternate spellings/forms for a single lowercase term."""
    lower = term.lower()
    return list(_SYNONYMS.get(lower, [])) + list(_REVERSE_SYNONYMS.get(lower, []))


def expand_query_terms(raw_terms: list[str]) -> list[str]:
    """Given the user's raw query tokens, return the widened set of terms
    (originals + stems + synonyms, including multi-word synonym phrases
    split back into individual tokens) to actually search for.
    """
    expanded: list[str] = []
    seen: set[str] = set()

    def add(term: str) -> None:
        cleaned = term.strip().lower()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            expanded.append(cleaned)

    for raw in raw_terms:
        add(raw)
        add(stem(raw))
        for syn in synonyms_for(raw):
            for word in syn.split():
                add(word)

    return expanded
