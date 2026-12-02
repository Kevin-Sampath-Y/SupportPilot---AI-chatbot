"""Optional semantic collection built with Gemini embeddings (hybrid retrieval alongside the offline hashing index).

Documents and queries are embedded with different task types. Any failure raises SemanticUnavailable so the
retriever can fall back to the offline index - it never silently mixes embedding spaces.
"""

import chromadb

from supportpilot.config import get_settings
from supportpilot.rag.chunker import KBChunk
from supportpilot.rag.store import RetrievedChunk

SEMANTIC_COLLECTION = "supportpilot_kb_semantic"


class SemanticUnavailable(RuntimeError):
    """The semantic index is off, empty, or the embedding service failed."""


def semantic_enabled() -> bool:
    """True when semantic retrieval should be attempted."""
    s = get_settings()
    flag = s.SEMANTIC_RETRIEVAL.lower()
    if flag == "off" or s.LLM_MODE.lower() == "off":
        return False
    return flag == "on" or bool(s.GEMINI_API_KEY)


def _embedder():  # noqa: ANN202
    from langchain_google_genai import GoogleGenerativeAIEmbeddings

    s = get_settings()
    return GoogleGenerativeAIEmbeddings(model=f"models/{s.GEMINI_EMBEDDING_MODEL}", google_api_key=s.GEMINI_API_KEY)


def embed_documents(texts: list[str]) -> list[list[float]]:
    """Embed KB chunks (task type: retrieval document)."""
    try:
        return _embedder().embed_documents(texts, task_type="RETRIEVAL_DOCUMENT")
    except Exception as exc:  # noqa: BLE001
        raise SemanticUnavailable(type(exc).__name__) from exc


def embed_query(text: str) -> list[float]:
    """Embed a customer query (task type: retrieval query)."""
    try:
        return _embedder().embed_query(text, task_type="RETRIEVAL_QUERY")
    except Exception as exc:  # noqa: BLE001
        raise SemanticUnavailable(type(exc).__name__) from exc


class SemanticStore:
    """Chroma collection holding precomputed Gemini embeddings."""

    def __init__(self, path: str | None = None) -> None:
        self.client = chromadb.PersistentClient(path=path or get_settings().CHROMA_PATH)
        self.collection = self.client.get_or_create_collection(SEMANTIC_COLLECTION, metadata={"hnsw:space": "cosine"})

    def rebuild(self, chunks: list[KBChunk]) -> int:
        """Re-embed and store all chunks."""
        vectors = embed_documents([c.text for c in chunks])
        self.client.delete_collection(SEMANTIC_COLLECTION)
        self.collection = self.client.get_or_create_collection(SEMANTIC_COLLECTION, metadata={"hnsw:space": "cosine"})
        self.collection.add(
            ids=[c.chunk_id for c in chunks],
            documents=[c.text for c in chunks],
            embeddings=vectors,
            metadatas=[
                {
                    "source_id": c.source_id,
                    "source_type": c.source_type,
                    "title": c.title,
                    "section": c.section or "",
                    "related_policy": c.related_policy or "",
                    "key_phrases": "|".join(c.key_phrases),
                }
                for c in chunks
            ],
        )
        return self.collection.count()

    def query(self, text: str, k: int) -> list[RetrievedChunk]:
        """Top-k by cosine similarity of Gemini embeddings."""
        if self.collection.count() == 0:
            raise SemanticUnavailable("empty semantic index")
        res = self.collection.query(query_embeddings=[embed_query(text)], n_results=min(k, self.collection.count()))
        out = []
        for cid, doc, meta, dist in zip(
            res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0], strict=True
        ):
            out.append(
                RetrievedChunk(
                    chunk_id=cid,
                    source_id=str(meta["source_id"]),
                    source_type=str(meta["source_type"]),
                    title=str(meta["title"]),
                    section=str(meta["section"]),
                    text=doc,
                    related_policy=str(meta["related_policy"]),
                    key_phrases=[p for p in str(meta["key_phrases"]).split("|") if p],
                    score=max(0.0, min(1.0, 1.0 - float(dist))),
                )
            )
        return out
