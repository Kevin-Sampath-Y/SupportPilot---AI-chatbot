"""Embeddings. Default is an offline, deterministic hashing embedding (lexical, not semantic)."""

import hashlib
import math
import re

from chromadb import Documents, EmbeddingFunction, Embeddings

from supportpilot.config import get_settings
from supportpilot.constants import EMBEDDING_DIM

STOPWORDS: frozenset[str] = frozenset(
    "a an the is are was be to of in on at for with and or but if it its i me my you your we our "
    "do does did can could would will please what how when where why who which this that these those "
    "have has had get got want need offer take long about any some".split()
)

SYNONYMS = {
    "delivery": "ship",
    "deliver": "ship",
    "deliveries": "ship",
    "dispatch": "ship",
    "courier": "ship",
    "refund": "refund",
    "reimburse": "refund",
    "returns": "return",
    "returned": "return",
}


def stem(token: str) -> str:
    """Tiny suffix stemmer: strip ing/ed/es/s, collapse a doubled consonant, then apply SYNONYMS."""
    word = token.lower()
    if word in SYNONYMS:
        return SYNONYMS[word]
    if len(word) > 3:
        for suffix in ("ing", "ed", "es", "s"):
            if word.endswith(suffix) and len(word) - len(suffix) >= 3:
                word = word[: -len(suffix)]
                if suffix in ("ing", "ed") and len(word) > 3 and word[-1] == word[-2] and word[-1] not in "lsz":
                    word = word[:-1]
                break
    return SYNONYMS.get(word, word)


def content_tokens(text: str) -> list[str]:
    """Lower-cased alphanumeric tokens minus stopwords and 1-char tokens, stemmed."""
    raw = re.findall(r"[a-z0-9]+", text.lower())
    return [stem(t) for t in raw if t not in STOPWORDS and len(t) > 1]


def hash_vector(text: str) -> list[float]:
    """384-dim signed hashing vector of the content tokens, L2-normalised."""
    vec = [0.0] * EMBEDDING_DIM
    for token in content_tokens(text):
        digest = hashlib.md5(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:8], "big") % EMBEDDING_DIM
        sign = 1.0 if digest[8] % 2 == 0 else -1.0
        vec[index] += sign * 1.0
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0:
        vec[0] = 1.0
        return vec
    return [v / norm for v in vec]


class HashingEmbedding(EmbeddingFunction[Documents]):
    """Chroma-compatible deterministic embedding (no network, no model download)."""

    def __init__(self) -> None:
        pass

    @staticmethod
    def name() -> str:
        """Registered embedding name."""
        return "supportpilot_hashing"

    def get_config(self) -> dict:
        """No configuration."""
        return {}

    @staticmethod
    def build_from_config(config: dict) -> "HashingEmbedding":
        """Rebuild from stored config."""
        return HashingEmbedding()

    def __call__(self, input: Documents) -> Embeddings:  # noqa: A002 - Chroma's signature
        return [hash_vector(doc) for doc in input]


class _GeminiEmbedding(EmbeddingFunction[Documents]):
    """Gemini embeddings via langchain; falls back to hashing on any error."""

    def __init__(self) -> None:
        pass

    @staticmethod
    def name() -> str:
        """Registered embedding name."""
        return "supportpilot_gemini"

    def get_config(self) -> dict:
        """No configuration."""
        return {}

    @staticmethod
    def build_from_config(config: dict) -> "_GeminiEmbedding":
        """Rebuild from stored config."""
        return _GeminiEmbedding()

    def __call__(self, input: Documents) -> Embeddings:  # noqa: A002
        try:
            from langchain_google_genai import GoogleGenerativeAIEmbeddings

            emb = GoogleGenerativeAIEmbeddings(
                model="models/gemini-embedding-001", google_api_key=get_settings().GEMINI_API_KEY
            )
            return emb.embed_documents(list(input))
        except Exception:  # noqa: BLE001 - any failure falls back to the offline embedding
            return [hash_vector(doc) for doc in input]


def get_embedding_function() -> EmbeddingFunction:
    """Pick the embedding backend from settings (hashing | chroma_default | gemini)."""
    backend = get_settings().EMBEDDING_BACKEND
    if backend == "chroma_default":
        from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

        return DefaultEmbeddingFunction()
    if backend == "gemini":
        return _GeminiEmbedding()
    return HashingEmbedding()
