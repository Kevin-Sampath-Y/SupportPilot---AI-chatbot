"""Retrieval with a deterministic grounding gate (similarity threshold AND lexical overlap)."""

import re
from functools import lru_cache

from pydantic import BaseModel

from supportpilot.config import get_settings
from supportpilot.constants import RETRIEVAL_TOP_K
from supportpilot.rag.embeddings import content_tokens, stem
from supportpilot.rag.semantic import SemanticStore, SemanticUnavailable, semantic_enabled
from supportpilot.rag.store import KBStore, RetrievedChunk


class RetrievalResult(BaseModel):
    """Top hits plus the grounding verdict."""

    hits: list[RetrievedChunk]
    grounded: bool
    best_score: float
    reason: str


@lru_cache
def _store() -> KBStore:
    return KBStore()


def reset_store_cache() -> None:
    """Forget the cached store (used after re-ingesting or changing paths)."""
    _store.cache_clear()


POOL_SIZE = 12  # candidates fetched from Chroma before the lexical rerank
RERANK_WEIGHT = 0.5
DURATION_BONUS = 0.3
_DURATION_QUESTION = re.compile(r"\b(when|how long|how many days|how soon)\b", re.IGNORECASE)


def _all_tokens(text: str) -> set[str]:
    """Stemmed tokens INCLUDING stopwords, so question shapes like 'how long ... take' are comparable."""
    return {stem(t) for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) > 1}


def _heading(chunk: RetrievedChunk) -> str:
    """The text a customer question should resemble: an FAQ question, or a policy title + section."""
    return chunk.title if chunk.source_type == "faq" else f"{chunk.title} {chunk.section}"


def _rerank(query: str, pool: list[RetrievedChunk]) -> list[RetrievedChunk]:
    """Order candidates by cosine + weighted Jaccard overlap with the heading (+ a bonus for 'days' answers
    when the customer asks a when / how-long question)."""
    q = _all_tokens(query)
    asks_duration = bool(_DURATION_QUESTION.search(query))

    def key(chunk: RetrievedChunk) -> float:
        h = _all_tokens(_heading(chunk))
        jaccard = len(q & h) / len(q | h) if q | h else 0.0
        bonus = DURATION_BONUS if asks_duration and "days" in chunk.text.lower() else 0.0
        return chunk.score + RERANK_WEIGHT * jaccard + bonus

    return sorted(pool, key=key, reverse=True)


def _fuse(lexical_ranked: list[RetrievedChunk], semantic_ranked: list[RetrievedChunk]) -> list[RetrievedChunk]:
    """Reciprocal-rank fusion of the offline (hashing + lexical rerank) ranking and the Gemini semantic ranking."""
    scores: dict[str, float] = {}
    by_id: dict[str, RetrievedChunk] = {}
    for ranking in (lexical_ranked, semantic_ranked):
        for rank, chunk in enumerate(ranking):
            scores[chunk.chunk_id] = scores.get(chunk.chunk_id, 0.0) + 1.0 / (60 + rank)
            by_id.setdefault(chunk.chunk_id, chunk)
    return [by_id[cid] for cid in sorted(scores, key=scores.get, reverse=True)]  # type: ignore[arg-type]


def retrieve(query: str, k: int = RETRIEVAL_TOP_K) -> RetrievalResult:
    """Hybrid retrieval: offline index always, plus Gemini semantic search when enabled (fusion by RRF).

    Falls back to the offline index alone if the semantic side is off or fails. The grounding gate is the
    calibrated offline gate OR a high-confidence semantic hit that also shares vocabulary with the query.
    """
    base = _retrieve_offline(query, k)
    if not semantic_enabled():
        return base
    try:
        sem = SemanticStore().query(query, POOL_SIZE)
    except SemanticUnavailable:
        return base
    fused = _fuse(base.hits, sem)[:k]
    sem_best = max((h.score for h in sem), default=0.0)
    top = sem[0] if sem else None
    sem_overlap = bool(top and set(content_tokens(query)) & set(content_tokens(top.text + " " + top.title)))
    grounded = base.grounded or (sem_best >= get_settings().MIN_SEMANTIC_SCORE and sem_overlap)
    return RetrievalResult(
        hits=fused,
        grounded=grounded,
        best_score=max(base.best_score, sem_best),
        reason=f"hybrid: {base.reason}; semantic={sem_best:.2f}",
    )


def _retrieve_offline(query: str, k: int = RETRIEVAL_TOP_K) -> RetrievalResult:
    """Query the offline KB.

    Candidates come from Chroma (cosine), are reranked lexically, and the top-k are returned.
    `grounded` needs the best cosine score >= MIN_RETRIEVAL_SCORE AND lexical overlap with the final top hit.
    """
    pool = _store().query(query, max(k, POOL_SIZE))
    if not pool:
        return RetrievalResult(hits=[], grounded=False, best_score=0.0, reason="empty knowledge base")
    best_cosine = max(h.score for h in pool)
    hits = _rerank(query, pool)[:k]
    best = hits[0]
    if best_cosine < get_settings().MIN_RETRIEVAL_SCORE:
        return RetrievalResult(hits=hits, grounded=False, best_score=best_cosine, reason="score below threshold")
    overlap = set(content_tokens(query)) & set(content_tokens(best.text + " " + best.title))
    if not overlap:
        return RetrievalResult(hits=hits, grounded=False, best_score=best_cosine, reason="no lexical overlap")
    return RetrievalResult(
        hits=hits, grounded=True, best_score=best_cosine, reason=f"overlap: {', '.join(sorted(overlap))}"
    )
