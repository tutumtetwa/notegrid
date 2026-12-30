from unittest import mock

import requests

from utils import summarize as s
from utils.sentiment import analyze_sentiment
from conftest import LECTURE


def test_split_handles_bullets_and_sentences():
    out = s.split_sentences("- First point here\n- Second point. And a third one!\n2) Numbered item")
    assert out == ["First point here", "Second point.", "And a third one!", "Numbered item"]


def test_textrank_keeps_central_sentences_in_order_and_drops_off_topic():
    sents = s.split_sentences(LECTURE)
    picked = s.textrank(sents, 3)
    assert picked == sorted(picked)
    assert not any("parking" in sents[i] for i in picked)


def test_length_setting_changes_summary_size():
    short = s.generate_summary(LECTURE, "short")["summary"]
    long = s.generate_summary(LECTURE, "long")["summary"]
    assert len(short.split()) < len(long.split()) < len(LECTURE.split())


def test_short_text_is_returned_unchanged():
    r = s.generate_summary("Just one line.", "medium")
    assert r["summary"] == "Just one line." and r["method"] == "Too short to shorten"


def test_key_terms_are_relevant_and_not_redundant():
    terms = s.key_terms(LECTURE)
    assert any("chlorophyll" in t or "photosynthesis" in t or "light" in t for t in terms)
    assert len(terms) == len(set(terms))


def test_hosted_model_used_when_token_set(monkeypatch):
    monkeypatch.setenv("HF_TOKEN", "x")
    fake = mock.Mock(status_code=200, json=lambda: [{"summary_text": "Plants turn light into sugar."}])
    fake.raise_for_status = lambda: None
    with mock.patch.object(s.requests, "post", return_value=fake):
        r = s.generate_summary(LECTURE)
    assert r == {**r, "summary": "Plants turn light into sugar.", "method": "AI summary (DistilBART)"}


def test_hosted_model_failure_falls_back_to_textrank(monkeypatch):
    monkeypatch.setenv("HF_TOKEN", "x")
    with mock.patch.object(s.requests, "post", side_effect=requests.Timeout()):
        r = s.generate_summary(LECTURE)
    assert r["method"] == "Key sentences (TextRank)" and r["summary"]


def test_sentiment_labels():
    assert analyze_sentiment("I love this, it is wonderful")[0] == "Positive"
    assert analyze_sentiment("This is terrible and awful")[0] == "Negative"
    assert analyze_sentiment("The meeting is at noon")[0] == "Neutral"


def test_thousands_of_short_lines_stay_small():
    """Regression: memory must grow with the text, not with the square of the sentence count."""
    import tracemalloc
    from itertools import product
    words = ["".join(p) for p in product("bcdfghjklmnpqrstvwxz", repeat=3)]
    text = "\n".join(words[i % len(words)] for i in range(12_500))
    tracemalloc.start()
    try:
        assert s.generate_summary(text)["summary"]
        assert tracemalloc.get_traced_memory()[1] < 100 * 1024 * 1024
    finally:
        tracemalloc.stop()


def test_textrank_matches_the_dense_formula():
    import numpy as np
    from sklearn.feature_extraction.text import TfidfVectorizer
    sentences = s.split_sentences(LECTURE)
    X = TfidfVectorizer(stop_words="english").fit_transform(sentences)
    sim = (X @ X.T).toarray()
    np.fill_diagonal(sim, 0)
    rows = sim.sum(axis=1, keepdims=True)
    rows[rows == 0] = 1
    r = np.full(len(sentences), 1 / len(sentences))
    for _ in range(100):
        r = 0.15 / len(sentences) + 0.85 * ((sim / rows).T @ r)
    for k in (1, 3, 5):
        assert s.textrank(sentences, k) == sorted(np.argsort(-r, kind="stable")[:k].tolist())
