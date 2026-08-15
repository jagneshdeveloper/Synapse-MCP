"""
semantic.py — a hand-rolled TF-IDF + cosine similarity layer.

What this buys you: relevance ranking that weights *distinctive* terms over
common ones. A query like "kubernetes rollout strategy" should weight
"kubernetes" far more heavily than "strategy" when scoring candidates --
the old pure OR-prefix matching in matching.py/store.py treats every
matched term equally, so a memory that only shares the word "strategy"
could rank the same as one that shares "kubernetes". TF-IDF fixes that by
down-weighting terms that show up in most of your memories and up-weighting
rare, specific ones.

What this does NOT buy you: true semantic/contextual search. Cosine
similarity between TF-IDF vectors is still zero for two documents that
share no vocabulary at all after stemming -- it can't connect "budget" to
"spending" the way a trained embedding model could. A real embeddings
backend needs a pretrained model, and fetching one needs a network call
this project's build/test environment doesn't have -- so it's left out
here, not because it wouldn't help, but because it can't be verified
without one. `tfidf_similarities()` below is written as a narrow, swappable
function so a real embeddings backend could later replace it without
touching store.py's blending logic.

The only new dependency this adds is numpy, for vectorized math -- no
model weights, no download, nothing that breaks "runs anywhere, offline,
forever."
"""

from __future__ import annotations

from collections import Counter

import numpy as np

from .matching import stem


def _tokenize(text: str) -> list[str]:
    """Lowercase, split on non-alphanumeric boundaries, stem each token.

    Reuses matching.stem() so the vocabulary here lines up with the same
    normalization recall() already applies via expand_query_terms -- e.g.
    "Deploys" and "deploying" collapse to the same TF-IDF dimension.
    """
    words: list[str] = []
    current: list[str] = []
    for ch in text.lower():
        if ch.isalnum():
            current.append(ch)
        elif current:
            words.append("".join(current))
            current = []
    if current:
        words.append("".join(current))
    return [stem(w) for w in words if w]


def tfidf_similarities(query: str, documents: list[tuple[int, str]]) -> dict[int, float]:
    """Cosine similarity in [0, 1] between the query and each document.

    documents: (memory_id, content) pairs forming the corpus to score
    against -- typically all active memories. Personal memory banks are
    small enough that recomputing this from scratch on every call is cheap
    and avoids the complexity (and staleness risk) of a persisted index;
    this is not built to scale to a huge shared corpus.

    Returns only ids with a positive score -- a zero similarity means no
    shared vocabulary, which isn't a signal worth carrying forward.
    """
    if not documents:
        return {}

    doc_tokens = {mid: _tokenize(content) for mid, content in documents}
    query_tokens = _tokenize(query)
    if not query_tokens:
        return {}

    vocab = sorted({t for toks in doc_tokens.values() for t in toks} | set(query_tokens))
    if not vocab:
        return {}
    index = {term: i for i, term in enumerate(vocab)}

    doc_freq = np.zeros(len(vocab))
    for toks in doc_tokens.values():
        for term in set(toks):
            doc_freq[index[term]] += 1
    # Smoothed idf (add-one on both numerator and denominator) so a term
    # appearing in every document still gets a small positive weight
    # instead of exactly zero.
    idf = np.log((1 + len(doc_tokens)) / (1 + doc_freq)) + 1

    def vectorize(tokens: list[str]) -> np.ndarray:
        vec = np.zeros(len(vocab))
        for term, count in Counter(tokens).items():
            if term in index:
                vec[index[term]] = count
        vec = vec * idf
        norm = np.linalg.norm(vec)
        return vec / norm if norm > 0 else vec

    query_vec = vectorize(query_tokens)
    if not np.any(query_vec):
        return {}

    scores: dict[int, float] = {}
    for mid, tokens in doc_tokens.items():
        doc_vec = vectorize(tokens)
        if not np.any(doc_vec):
            continue
        similarity = float(np.dot(query_vec, doc_vec))
        if similarity > 1e-9:
            scores[mid] = similarity
    return scores
