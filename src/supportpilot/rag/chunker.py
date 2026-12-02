"""Load the knowledge base into deterministic chunks (FAQ = 1 chunk, policy = 1 chunk per ## section)."""

import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel


class KBChunk(BaseModel):
    """One retrievable piece of the knowledge base."""

    chunk_id: str
    source_id: str
    source_type: Literal["faq", "policy"]
    title: str
    section: str | None = None
    text: str
    related_policy: str | None = None
    key_phrases: list[str] = []


def slug(text: str) -> str:
    """Lower-case, hyphenated identifier from a heading."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _load_faqs(path: Path) -> list[KBChunk]:
    entries = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    return [
        KBChunk(
            chunk_id=e["id"],
            source_id=e["id"],
            source_type="faq",
            title=e["question"],
            text=f"{e['question']}\n{e['answer']}",
            related_policy=e.get("related_policy"),
            key_phrases=list(e.get("key_phrases", [])),
        )
        for e in entries
    ]


def _load_policy(path: Path) -> list[KBChunk]:
    raw = path.read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", raw, re.S)
    if not match:
        raise ValueError(f"{path.name}: missing YAML front matter")
    meta = yaml.safe_load(match.group(1))
    chunks: list[KBChunk] = []
    for block in re.split(r"^## ", match.group(2), flags=re.M)[1:]:
        heading, _, body = block.partition("\n")
        heading, body = heading.strip(), body.strip()
        chunks.append(
            KBChunk(
                chunk_id=f"{meta['id']}#{slug(heading)}",
                source_id=meta["id"],
                source_type="policy",
                title=meta["title"],
                section=heading,
                text=f"{heading}: {body}",
            )
        )
    return chunks


def load_kb(kb_dir: str | Path) -> list[KBChunk]:
    """Return all chunks: FAQs first, then policies sorted by file name."""
    root = Path(kb_dir)
    chunks = _load_faqs(root / "faqs.yaml")
    for path in sorted((root / "policies").glob("*.md")):
        chunks.extend(_load_policy(path))
    return chunks
