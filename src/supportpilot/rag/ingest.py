"""Load the KB directory into Chroma (offline hashing index, plus the Gemini semantic index when enabled)."""

from supportpilot.config import get_settings
from supportpilot.logging_setup import log_event
from supportpilot.rag.chunker import load_kb
from supportpilot.rag.retriever import reset_store_cache
from supportpilot.rag.semantic import SemanticStore, SemanticUnavailable, semantic_enabled
from supportpilot.rag.store import KBStore


def ingest_kb(reset: bool = True) -> int:
    """Chunk and store the knowledge base; returns the number of chunks in the offline index."""
    chunks = load_kb(get_settings().KB_DIR)
    store = KBStore()
    if reset:
        store.reset()
    store.add_chunks(chunks)
    if semantic_enabled():
        try:
            n = SemanticStore().rebuild(chunks)
            log_event("semantic_index_built", chunks=n)
        except SemanticUnavailable as exc:
            log_event("semantic_index_failed", error=str(exc))
    reset_store_cache()
    return store.count()
