"""Entity extraction and small text predicates (rule-based, deterministic)."""

import re

from supportpilot.constants import EMAIL_PATTERN, ORDER_ID_PATTERN

_ORDER_RE = re.compile(ORDER_ID_PATTERN, re.IGNORECASE)
_EMAIL_RE = re.compile(EMAIL_PATTERN)
_DISSATISFIED_RE = re.compile(
    r"does not answer|doesn't answer|did not answer|didn't answer|not helpful|that's not what i asked|"
    r"that is not what i asked|useless answer|you didn't understand|not what i meant",
    re.IGNORECASE,
)
_EXISTING_ORDER_RE = re.compile(r"\b(it|this|that|the order|my order|that order)\b", re.IGNORECASE)


def normalize_order_id(raw: str) -> str:
    """'qc10001' / 'QC-10001' -> 'QC-10001'."""
    digits = re.sub(r"\D", "", raw)
    return f"QC-{digits}"


def extract_order_id(text: str) -> str | None:
    """First order id in the text, normalised, or None."""
    match = _ORDER_RE.search(text)
    return normalize_order_id(match.group(0)) if match else None


def extract_email(text: str) -> str | None:
    """First email in the text, lower-cased, or None."""
    match = _EMAIL_RE.search(text)
    return match.group(0).lower() if match else None


def extract_entities(text: str) -> dict:
    """Entities found in this message, e.g. {'order_id': 'QC-10001', 'email': 'a@example.com'}."""
    entities: dict = {}
    order_id = extract_order_id(text)
    if order_id:
        entities["order_id"] = order_id
    email = extract_email(text)
    if email:
        entities["email"] = email
    return entities


def is_dissatisfied_with_answer(text: str) -> bool:
    """True when the customer says the previous answer did not help."""
    return bool(_DISSATISFIED_RE.search(text))


def refers_to_existing_order(text: str) -> bool:
    """True when the message points back to an order ('it', 'my order', ...)."""
    return bool(_EXISTING_ORDER_RE.search(text))
