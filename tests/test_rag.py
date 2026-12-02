"""RAG tests: tokenisation, KB integrity, retrieval, grounding gate, calibration."""

import re
from pathlib import Path

import pytest

from supportpilot.rag.calibration import NEGATIVE, POSITIVE
from supportpilot.rag.chunker import load_kb
from supportpilot.rag.embeddings import content_tokens, hash_vector
from supportpilot.rag.retriever import retrieve

KB_DIR = Path(__file__).resolve().parent.parent / "kb"


def test_content_tokens():
    assert content_tokens("What is your return policy?") == ["return", "policy"]
    assert content_tokens("How long does standard shipping take?") == ["standard", "ship"]
    assert content_tokens("Do you offer gift wrapping with a handwritten note in Japanese?") == [
        "gift",
        "wrap",
        "handwritten",
        "note",
        "japanese",
    ]


def test_synonyms_map_delivery_to_ship():
    assert content_tokens("delivery") == ["ship"] and content_tokens("deliveries") == ["ship"]


def test_hash_vector_is_unit_and_deterministic():
    v = hash_vector("return policy")
    assert len(v) == 384 and abs(sum(x * x for x in v) - 1.0) < 1e-9
    assert v == hash_vector("return policy")
    assert hash_vector("the a an")[0] == 1.0  # zero vector -> unit vector on index 0


def test_kb_chunk_counts():
    chunks = load_kb(KB_DIR)
    faq = [c for c in chunks if c.source_type == "faq"]
    pol = [c for c in chunks if c.source_type == "policy"]
    assert len(faq) == 20 and len(pol) >= 15 and len(chunks) >= 35
    assert len({c.chunk_id for c in chunks}) == len(chunks)


def test_kb_text_rules():
    text = " ".join(p.read_text(encoding="utf-8") for p in list(KB_DIR.rglob("*.md")) + list(KB_DIR.rglob("*.yaml")))
    assert "30 days" in text and "business days" in text
    for word in ("gift", "wrap", "wrapping", "handwritten", "note", "japanese"):
        assert word not in text.lower(), word
    assert "@" not in text


def test_top1_return_policy():
    top = retrieve("What is your return policy?").hits[0]
    assert top.source_id in {"FAQ-001", "POL-RETURNS-01"}


def test_top1_shipping_time():
    top = retrieve("How long does standard shipping take?").hits[0]
    assert top.source_id in {"FAQ-002", "POL-SHIPPING-01"}


def test_unanswerable_question_not_grounded():
    res = retrieve("Do you offer gift wrapping with a handwritten note in Japanese?")
    assert res.grounded is False


@pytest.mark.parametrize(("query", "expected"), POSITIVE)
def test_positive_queries(query, expected):
    res = retrieve(query)
    assert res.grounded, res.reason
    assert res.hits[0].chunk_id in expected


@pytest.mark.parametrize("query", NEGATIVE)
def test_negative_queries(query):
    assert retrieve(query).grounded is False


def test_calibration_sizes():
    assert len(POSITIVE) >= 12 and len(NEGATIVE) >= 8


def test_all_emails_in_repo_kb_absent():
    assert not re.search(r"@", " ".join(p.read_text(encoding="utf-8") for p in KB_DIR.rglob("*") if p.is_file()))
