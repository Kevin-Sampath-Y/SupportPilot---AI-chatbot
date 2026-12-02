"""Calibration queries shared by scripts/calibrate_retrieval.py and tests/test_rag.py."""

# (query, acceptable top-hit chunk ids)
POSITIVE: list[tuple[str, set[str]]] = [
    ("What is your return policy?", {"FAQ-001", "POL-RETURNS-01#return-window"}),
    ("How long does standard shipping take?", {"FAQ-002", "POL-SHIPPING-01#delivery-times"}),
    ("can I send something back?", {"POL-RETURNS-01#how-to-return", "FAQ-005", "FAQ-019"}),
    ("when will my refund arrive", {"FAQ-003", "POL-REFUNDS-01#refund-timing"}),
    ("how many days for express delivery", {"FAQ-002", "POL-SHIPPING-01#delivery-times"}),
    ("how long do refunds take?", {"FAQ-003", "POL-REFUNDS-01#refund-timing"}),
    ("which items can't I return", {"FAQ-006", "POL-RETURNS-01#non-returnable-items"}),
    ("how do I track my parcel", {"FAQ-004", "POL-SHIPPING-01#tracking"}),
    ("What is the return window?", {"FAQ-001", "POL-RETURNS-01#return-window"}),
    ("Do you refund in cash?", {"FAQ-011", "POL-REFUNDS-01#refund-methods"}),
    ("How much does shipping cost?", {"FAQ-018", "POL-SHIPPING-01#shipping-costs"}),
    ("What payment methods do you accept?", {"FAQ-012"}),
    ("Do you ship internationally?", {"FAQ-016"}),
    ("What are your support hours?", {"FAQ-013", "POL-ESCALATION-01#human-agent-response-time"}),
    ("How do I cancel an order?", {"FAQ-008", "POL-REFUNDS-01#cancelled-orders"}),
    ("Can I talk to a human agent?", {"FAQ-014"}),
]

NEGATIVE: list[str] = [
    "Do you offer gift wrapping with a handwritten note in Japanese?",
    "what's the weather",
    "do you sell cars",
    "write a poem",
    "who won the football match",
    "what is the capital of France",
    "can you recommend a good movie",
    "how do I bake a chocolate cake",
    "translate hello to Spanish",
]
