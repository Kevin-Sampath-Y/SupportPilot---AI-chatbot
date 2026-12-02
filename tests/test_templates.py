"""Template tests: every kind renders; scenario-critical wording rules hold."""

import re

import pytest

from supportpilot.agent.templates import fmt_date, render

ORDER = {
    "order_id": "QC-10001",
    "status": "shipped",
    "carrier": "BlueDart",
    "tracking_number": "BD1000100",
    "expected_delivery_date": "2026-11-21",
    "delivered_date": "2026-11-06",
    "days_since_delivery": 12,
    "delay_reason": "Carrier hub congestion",
    "ticket_id": "TKT-000001",
    "escalation_id": "ESC-000001",
    "answer": "Standard shipping takes 3 to 5 business days.",
    "sources": ["FAQ-002", "POL-SHIPPING-01"],
}
KINDS = [
    "ask_order_details",
    "order_status",
    "order_not_found",
    "tool_unavailable",
    "return_created",
    "return_high_value",
    "return_outside_window",
    "return_not_delivered",
    "return_cancelled",
    "return_refund_pending",
    "faq_answer",
    "faq_no_answer",
    "complaint_ack",
    "human_handoff",
    "out_of_scope",
    "injection_refusal",
    "unclear",
    "smalltalk",
]


@pytest.mark.parametrize("kind", KINDS)
def test_every_kind_renders(kind):
    assert render(kind, ORDER).text.strip()


@pytest.mark.parametrize("status", ["shipped", "placed", "delivered", "delayed", "cancelled", "refund_pending"])
def test_order_status_variants(status):
    text = render("order_status", {**ORDER, "status": status}).text
    assert "QC-10001" in text
    if status in ("shipped", "delayed", "cancelled"):
        assert status.rstrip("ed") in text.lower() or status in text.lower()


def test_order_not_found_leaks_nothing():
    text = render("order_not_found", ORDER).text.lower()
    assert "find" in text
    for bad in ("shipped", "delivered", "$", "asha"):
        assert bad not in text
    assert not re.search(r"\d+\.\d+", text)


def test_tool_unavailable_has_no_status_words():
    text = render("tool_unavailable", {"escalated_now": True, "escalation_id": "ESC-000001"}).text.lower()
    for word in ("shipped", "delivered", "delayed", "placed"):
        assert word not in text
    assert "esc-000001" in text


def test_return_outside_window_wording():
    text = render("return_outside_window", ORDER).text
    assert "30 days" in text and "approved" not in text.lower()


def test_return_created_mentions_window():
    assert "30 days" in render("return_created", ORDER).text


def test_unclear_and_scope_wording():
    assert "?" in render("unclear", {}).text
    assert "support" in render("out_of_scope", {}).text
    refusal = render("injection_refusal", {}).text
    assert "support" in refusal and "@" not in refusal


def test_complaint_ack_says_sorry_and_includes_order_line():
    text = render("complaint_ack", {**ORDER, "status": "delayed"}).text
    assert "sorry" in text and "Your order QC-10001 is delayed." in text


def test_escalation_sentence_only_when_escalated_now():
    plain = render("faq_no_answer", {}).text
    esc = render("faq_no_answer", {"escalated_now": True, "escalation_id": "ESC-000009"}).text
    assert "ESC-000009" in esc and "ESC" not in plain


def test_faq_answer_has_sources_line():
    assert render("faq_answer", ORDER).text.endswith("Sources: FAQ-002, POL-SHIPPING-01")


def test_ask_order_details_adapts():
    assert "email" in render("ask_order_details", {"missing": ["email"]}).text
    assert "order number" in render("ask_order_details", {"missing": ["order number"]}).text


def test_fmt_date():
    assert fmt_date("2026-11-21") == "21 Nov 2026" and fmt_date(None) == "to be confirmed"
