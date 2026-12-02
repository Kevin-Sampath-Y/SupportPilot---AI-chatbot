"""Thin wrapper around a persistent Chroma collection."""

import chromadb
from pydantic import BaseModel

from supportpilot.config import get_settings
from supportpilot.rag.chunker import KBChunk
from supportpilot.rag.embeddings import get_embedding_function

COLLECTION = "supportpilot_kb"


class RetrievedChunk(BaseModel):
    """A chunk returned by a query, with cosine similarity score."""

    chunk_id: str
    source_id: str
    source_type: str
    title: str
    section: str
    text: str
    related_policy: str
    key_phrases: list[str]
    score: float  # 1 - cosine distance, clipped to [0, 1]


class KBStore:
    """Chroma-backed knowledge-base store."""

    def __init__(self, path: str | None = None, embedding_function=None) -> None:  # noqa: ANN001
        self.client = chromadb.PersistentClient(path=path or get_settings().CHROMA_PATH)
        self.embedding_function = embedding_function or get_embedding_function()
        self.collection = self._open()

    def _open(self):  # noqa: ANN202
        return self.client.get_or_create_collection(
            COLLECTION, embedding_function=self.embedding_function, metadata={"hnsw:space": "cosine"}
        )

    def reset(self) -> None:
        """Drop and recreate the collection."""
        try:
            self.client.delete_collection(COLLECTION)
        except Exception:  # noqa: BLE001 - collection may not exist yet
            pass
        self.collection = self._open()

    def add_chunks(self, chunks: list[KBChunk]) -> None:
        """Embed and store chunks."""
        if not chunks:
            return
        self.collection.add(
            ids=[c.chunk_id for c in chunks],
            documents=[c.text for c in chunks],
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

    def query(self, text: str, k: int) -> list[RetrievedChunk]:
        """Top-k chunks by cosine similarity."""
        if self.count() == 0:
            return []
        res = self.collection.query(query_texts=[text], n_results=min(k, self.count()))
        hits: list[RetrievedChunk] = []
        for cid, doc, meta, dist in zip(
            res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0], strict=True
        ):
            phrases = [p for p in str(meta["key_phrases"]).split("|") if p]
            hits.append(
                RetrievedChunk(
                    chunk_id=cid,
                    source_id=str(meta["source_id"]),
                    source_type=str(meta["source_type"]),
                    title=str(meta["title"]),
                    section=str(meta["section"]),
                    text=doc,
                    related_policy=str(meta["related_policy"]),
                    key_phrases=phrases,
                    score=max(0.0, min(1.0, 1.0 - float(dist))),
                )
            )
        return hits

    def count(self) -> int:
        """Number of stored chunks."""
        return self.collection.count()
