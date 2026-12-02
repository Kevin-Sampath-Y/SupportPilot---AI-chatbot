"""Hybrid retrieval: fusion logic and graceful fallback (the Gemini embedder is replaced by a fake)."""

import pytest

from supportpilot.config import get_settings
from supportpilot.rag import retriever, semantic
from supportpilot.rag.chunker import load_kb


def _fake_vec(text: str) -> list[float]:
    """Tiny deterministic 'semantic' space: counts of a few concept words."""
    t = text.lower()
    return [
        float(any(w in t for w in g)) + 0.01
        for g in (("return", "refund", "send back"), ("ship", "deliver", "arrive"), ("pay", "card", "cod"))
    ]


@pytest.fixture()
def semantic_on(monkeypatch):
    monkeypatch.setenv("SEMANTIC_RETRIEVAL", "on")
    monkeypatch.setenv("LLM_MODE", "demo")
    get_settings.cache_clear()
    monkeypatch.setattr(semantic, "embed_documents", lambda texts: [_fake_vec(t) for t in texts])
    monkeypatch.setattr(semantic, "embed_query", _fake_vec)
    yield
    monkeypatch.undo()
    get_settings.cache_clear()
    retriever.reset_store_cache()


def test_semantic_index_builds_and_fuses(semantic_on, monkeypatch):
    chunks = load_kb(get_settings().KB_DIR)
    assert semantic.SemanticStore().rebuild(chunks) == len(chunks)
    res = retriever.retrieve("how do I send back an item for a refund")
    assert res.hits and "hybrid" in res.reason


def test_falls_back_to_offline_when_embedding_service_fails(semantic_on, monkeypatch):
    def boom(_t):  # noqa: ANN001, ANN202
        raise semantic.SemanticUnavailable("down")

    semantic.SemanticStore().rebuild(load_kb(get_settings().KB_DIR))
    monkeypatch.setattr(semantic, "embed_query", boom)
    res = retriever.retrieve("What is your return window?")
    assert res.grounded and "hybrid" not in res.reason


def test_semantic_is_off_without_key_by_default(monkeypatch):
    monkeypatch.setenv("SEMANTIC_RETRIEVAL", "auto")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()
    assert semantic.semantic_enabled() is False
    monkeypatch.undo()
    get_settings.cache_clear()
