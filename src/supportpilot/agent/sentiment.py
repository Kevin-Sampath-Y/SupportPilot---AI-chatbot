"""Lexicon-based sentiment scoring (deterministic, explainable)."""

import re

from supportpilot.constants import EMAIL_PATTERN, ORDER_ID_PATTERN, Sentiment

ANGRY_TERMS = [
    "ridiculous",
    "unacceptable",
    "furious",
    "outrageous",
    "worst",
    "scam",
    "fed up",
    "sick of",
    "nobody answers",
    "disgusting",
    "pathetic",
]
NEGATIVE_TERMS = [
    "late",
    "delay",
    "delayed",
    "terrible",
    "awful",
    "useless",
    "annoyed",
    "disappointed",
    "angry",
    "upset",
    "still waiting",
    "never arrived",
    "bad",
    "horrible",
    "frustrated",
    "rude",
]
_POSITIVE_RE = re.compile(r"thank|great|love|perfect|awesome", re.IGNORECASE)


def _strip_entities(text: str) -> str:
    text = re.sub(ORDER_ID_PATTERN, " ", text, flags=re.IGNORECASE)
    return re.sub(EMAIL_PATTERN, " ", text)


def _count_terms(text: str, terms: list[str]) -> int:
    return sum(1 for term in terms if re.search(rf"\b{re.escape(term)}\b", text, re.IGNORECASE))


def analyze_sentiment(text: str) -> tuple[Sentiment, int]:
    """Return (label, numeric score). >=3 angry, 1-2 negative, else positive/neutral."""
    clean = _strip_entities(text)
    score = 2 * _count_terms(clean, ANGRY_TERMS) + _count_terms(clean, NEGATIVE_TERMS)
    words = [w for w in re.findall(r"[A-Za-z]+", clean) if len(w) >= 2]
    if len(words) >= 3 and sum(1 for w in words if w.isupper()) / len(words) >= 0.6:
        score += 2
    if "!!" in clean:
        score += 1
    if score >= 3:
        return Sentiment.angry, score
    if score >= 1:
        return Sentiment.negative, score
    if _POSITIVE_RE.search(clean):
        return Sentiment.positive, score
    return Sentiment.neutral, score
