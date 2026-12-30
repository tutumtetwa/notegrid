"""Summaries that fit on a 512 MB free server.

Default: extractive TextRank. Each sentence becomes a TF-IDF vector, sentences are linked by cosine
similarity, and PageRank scores how central each one is. The top sentences come back in their original
order. It's pure scikit-learn and numpy: milliseconds per note, no model download.

Optional: set HF_TOKEN to get an abstractive summary from DistilBART through the Hugging Face
Inference API. Any error or timeout falls back to TextRank, so a summary always comes back.
"""
import os
import re

import numpy as np
import requests
from sklearn.feature_extraction.text import TfidfVectorizer

HF_MODEL_URL = os.getenv(
    "HF_MODEL_URL", "https://router.huggingface.co/hf-inference/models/sshleifer/distilbart-cnn-12-6"
)
# share of sentences kept, and a cap, per length setting
LENGTHS = {"short": (0.15, 3), "medium": (0.25, 5), "long": (0.40, 8)}
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[\"'(\[]?[A-Z0-9])")


def split_sentences(text):
    """Split on line breaks first (notes are often bullet lists), then on sentence ends."""
    out = []
    for line in re.split(r"\n+", text):
        line = re.sub(r"^\s*([-*•]|\d+[.)])\s+", "", line).strip()
        out.extend(s.strip() for s in _SENTENCE_END.split(line) if len(s.strip()) > 2)
    return out


def textrank(sentences, k, damping=0.85, iters=100):
    """Return indexes of the k most central sentences, in original order."""
    n = len(sentences)
    if n <= k:
        return list(range(n))
    try:
        X = TfidfVectorizer(stop_words="english").fit_transform(sentences)
    except ValueError:  # nothing but stop words
        return list(range(k))
    # Rows are L2-normalised, so X @ X.T is cosine similarity. It's applied in two sparse steps
    # and never built, so memory grows with the text instead of with the square of the sentence count.
    own = np.asarray(X.multiply(X).sum(axis=1)).ravel()  # each sentence's similarity to itself, left out

    def sim(v):
        return X @ (X.T @ v) - own * v

    rows = sim(np.ones(n))
    rows[rows < 1e-9] = 1
    r = np.full(n, 1 / n)
    for _ in range(iters):
        nxt = (1 - damping) / n + damping * sim(r / rows)
        done = np.abs(nxt - r).sum() < 1e-8
        r = nxt
        if done:
            break
    return sorted(np.argsort(-r, kind="stable")[:k].tolist())


def key_terms(text, top=6):
    try:
        v = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z-]+\b")
        X = v.fit_transform(split_sentences(text) or [text])
    except ValueError:
        return []
    scores = np.asarray(X.sum(axis=0)).ravel()
    terms = v.get_feature_names_out()
    picked = []
    for i in np.argsort(-scores):
        t = terms[i]
        if any(t in p or p in t for p in picked):  # skip "climate" when "climate change" is in
            continue
        picked.append(t)
        if len(picked) == top:
            break
    return picked


def _abstractive(text, length):
    token = os.getenv("HF_TOKEN")
    if not token:
        return None
    max_len = {"short": 60, "medium": 120, "long": 220}.get(length, 120)
    try:
        r = requests.post(
            HF_MODEL_URL,
            headers={"Authorization": f"Bearer {token}"},
            json={"inputs": text[:4000], "parameters": {"max_length": max_len, "min_length": max_len // 3, "do_sample": False}},
            timeout=25,
        )
        r.raise_for_status()
        out = r.json()
        summary = out[0].get("summary_text", "").strip() if isinstance(out, list) and out else ""
        return summary or None
    except (requests.RequestException, ValueError, KeyError, IndexError, AttributeError):
        return None


def generate_summary(text, length="medium"):
    """Returns {"summary", "method", "key_terms"}."""
    length = length if length in LENGTHS else "medium"
    sentences = split_sentences(text)
    terms = key_terms(text)
    if len(sentences) < 3 or len(text.split()) < 40:
        return {"summary": text.strip(), "method": "Too short to shorten", "key_terms": terms}
    ai = _abstractive(text, length)
    if ai:
        return {"summary": ai, "method": "AI summary (DistilBART)", "key_terms": terms}
    share, cap = LENGTHS[length]
    k = max(1, min(cap, round(len(sentences) * share)))
    picked = [sentences[i] for i in textrank(sentences, k)]
    return {"summary": " ".join(picked), "method": "Key sentences (TextRank)", "key_terms": terms}
