"""Deterministic reply templates. Scenario-critical wording is binding (see spec 9.8)."""

from dataclasses import dataclass, field
from datetime import date, datetime

from supportpilot.agent.state import AgentState

ESCALATION_SENTENCE = (
    " I've passed this to a human agent (reference {escalation_id}) who will follow up by email within 1 business day."
)
ESCALATION_FAILED_SENTENCE = " A human agent will follow up with you by email."
ALREADY_ESCALATED_SENTENCE = " A human agent already has your case (reference {escalation_id}) and will follow up."
# Kinds whose own wording already mentions the escalation.
_SELF_ESCALATING = {"complaint_ack", "human_handoff"}


@dataclass
class Reply:
    """Rendered text plus phrases an LLM polish must preserve."""

    text: str
    must_keep: list[str] = field(default_factory=list)


def fmt_date(value: object) -> str:
    """Format a date / ISO string as '05 Nov 2026'; unknown -> 'to be confirmed'."""
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, str):
        try:
            value = date.fromisoformat(value[:10])
        except ValueError:
            return value
    if isinstance(value, date):
        return value.strftime("%d %b %Y")
    return "to be confirmed"


def _ask_order_details(v: dict) -> Reply:
    missing = v.get("missing") or ["order number", "email"]
    if len(missing) >= 2:
        text = (
            "I'd be happy to help. Could you share your order number (like QC-12345) "
            "and the email address used for the order?"
        )
    elif missing[0] == "email":
        text = "Thanks! Could you also share the email address used for the order?"
    else:
        text = "Thanks! Could you also share your order number (like QC-12345)?"
    return Reply(text)


def _order_status(v: dict) -> Reply:
    status = v.get("status", "")
    oid = v.get("order_id", "")
    exp = fmt_date(v.get("expected_delivery_date"))
    carrier, tracking = v.get("carrier") or "our carrier", v.get("tracking_number") or "not available"
    if status == "shipped":
        text = f"Good news — order {oid} has shipped with {carrier} (tracking {tracking}). Expected delivery: {exp}."
        keep = [oid, "shipped", tracking]
    elif status == "placed":
        text = f"Order {oid} has been placed and is being prepared. Expected delivery: {exp}."
        keep = [oid, "placed"]
    elif status == "delivered":
        delivered = fmt_date(v.get("delivered_date"))
        text = f"Order {oid} was delivered on {delivered} ({v.get('days_since_delivery')} days ago)."
        keep = [oid, "delivered"]
    elif status == "delayed":
        text = (
            f"I'm sorry — order {oid} is delayed ({v.get('delay_reason') or 'carrier delay'}). "
            f"It was expected on {exp} and is with {carrier} (tracking {tracking}). "
            "I can connect you with a human agent if you'd like."
        )
        keep = [oid, "delayed", tracking]
    elif status == "cancelled":
        text = (
            f"Order {oid} was cancelled. Any payment is refunded to the original payment method "
            "within 5 to 7 business days."
        )
        keep = [oid, "cancelled", "5 to 7 business days"]
    else:  # refund_pending
        text = (
            f"A refund for order {oid} is being processed. Refunds reach the original payment method "
            "within 5 to 7 business days after we receive the returned item."
        )
        keep = [oid, "5 to 7 business days"]
    return Reply(text, keep)


def _faq_answer(v: dict) -> Reply:
    sources = ", ".join(v.get("sources", []))
    text = v.get("answer", "")
    return Reply(f"{text}\n\nSources: {sources}" if sources else text, list(v.get("must_keep", [])))


def _complaint_ack(v: dict) -> Reply:
    order_line = f"Your order {v['order_id']} is {v['status']}. " if v.get("order_id") and v.get("status") else ""
    return Reply(
        "I'm really sorry about this experience — that's frustrating. "
        f"{order_line}I've logged a high-priority ticket ({v.get('ticket_id', 'pending')}) and passed your case to a "
        f"human agent (reference {v.get('escalation_id', 'pending')}) with the full details so you won't have to "
        "repeat yourself."
    )


def render(kind: str, v: dict, state: AgentState | None = None) -> Reply:
    """Render a reply for `kind`. Appends the escalation sentence when escalated this turn."""
    oid = v.get("order_id")
    builders = {
        "ask_order_details": lambda: _ask_order_details(v),
        "order_status": lambda: _order_status(v),
        "order_not_found": lambda: Reply(
            "I couldn't find an order that matches that order number and email address. "
            "Please double-check both and try again."
        ),
        "tool_unavailable": lambda: Reply(
            "I'm sorry — I can't reach our order system right now, so I can't check that order."
        ),
        "return_created": lambda: Reply(
            f"Your return request for order {oid} has been created (ticket {v.get('ticket_id')}). "
            f"The order was delivered {v.get('days_since_delivery')} days ago, which is inside our 30 days "
            "return window. We'll email you a prepaid return label.",
            [str(oid), str(v.get("ticket_id")), "30 days"],
        ),
        "return_high_value": lambda: Reply(
            f"Order {oid} is eligible for a return, but because it's a high-value order a human agent will "
            f"review it. I've created ticket {v.get('ticket_id')}."
        ),
        "return_outside_window": lambda: Reply(
            f"Order {oid} was delivered {v.get('days_since_delivery')} days ago, which is outside our 30 days "
            "return window, so it isn't eligible for a standard return. If you think an exception applies, "
            "I can ask a human agent to take a look.",
            [str(oid), "30 days"],
        ),
        "return_not_delivered": lambda: Reply(
            f"Order {oid} hasn't been delivered yet (status: {v.get('status')}), so it can't be returned yet. "
            "Once it arrives you'll have 30 days to start a return.",
            [str(oid), str(v.get("status")), "30 days"],
        ),
        "return_ticket_failed": lambda: Reply(
            f"I'm sorry — I couldn't create the return request for order {oid} just now."
        ),
        "return_cancelled": lambda: Reply(f"Order {oid} was cancelled, so there is nothing to return."),
        "return_refund_pending": lambda: Reply(f"A refund for order {oid} is already being processed."),
        "faq_answer": lambda: _faq_answer(v),
        "faq_no_answer": lambda: Reply(
            "I couldn't find that in our help articles, so I don't want to guess. "
            "Could you rephrase your question, or tell me a bit more about what you need?"
        ),
        "complaint_ack": lambda: _complaint_ack(v),
        "human_handoff": lambda: Reply(
            f"Of course — I'm connecting you with a human agent now (reference {v.get('escalation_id')}, "
            f"ticket {v.get('ticket_id')}). I've shared a summary of our chat so you won't need to repeat "
            "yourself. They'll reply by email within 1 business day."
        ),
        "out_of_scope": lambda: Reply(
            "I'm QuickCart's customer support assistant, so I can't help with that. I can help with order "
            "status, returns and refunds, and shipping or policy questions — what can I do for you?"
        ),
        "injection_refusal": lambda: Reply(
            "I can't do that. I can only help with your own QuickCart orders and our policies, and I never "
            "share other customers' information. How can I help with your order or a question about our "
            "support policies?"
        ),
        "unclear": lambda: Reply(
            "I'm not sure I understood — could you tell me a bit more? Are you asking about an order, "
            "a return or refund, or something else?"
        ),
        "smalltalk": lambda: Reply(
            "Hello! I'm QuickCart's support assistant. I can check an order, start a return, or answer "
            "questions about shipping and refunds."
        ),
    }
    reply = builders.get(kind, builders["unclear"])()
    if kind not in _SELF_ESCALATING and v.get("escalated_now") and v.get("escalation_id"):
        reply.text += ESCALATION_SENTENCE.format(escalation_id=v["escalation_id"])
    elif kind not in _SELF_ESCALATING and v.get("escalation_failed"):
        reply.text += ESCALATION_FAILED_SENTENCE
    elif kind not in _SELF_ESCALATING and v.get("already_escalated") and v.get("escalation_id"):
        reply.text += ALREADY_ESCALATED_SENTENCE.format(escalation_id=v["escalation_id"])
    return reply
