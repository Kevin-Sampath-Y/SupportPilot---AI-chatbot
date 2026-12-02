"""LangGraph node functions. Each node receives the state and returns only the keys it changed."""

import time
from datetime import UTC, datetime

from supportpilot.agent.escalation import build_handoff_summary, should_escalate, ticket_spec
from supportpilot.agent.guardrails import guard_reply, mask_email, redact_emails, sanitize_user_text
from supportpilot.agent.intent import classify_intent
from supportpilot.agent.nlu import extract_entities
from supportpilot.agent.polish import improve_handoff, polish_or_keep
from supportpilot.agent.sentiment import analyze_sentiment
from supportpilot.agent.state import AgentState
from supportpilot.agent.templates import render
from supportpilot.agent.tools import call_tool
from supportpilot.constants import (
    HIGH_VALUE_REFUND_THRESHOLD,
    RETURN_WINDOW_DAYS,
    EscalationReason,
    Intent,
    Sentiment,
    TicketPriority,
    TicketType,
    Tool,
)
from supportpilot.logging_setup import log_event

_MISSING = object()


def _delta(before: AgentState, after: dict) -> dict:
    """Keys of `after` that differ from `before` (the reducer-managed `messages` list is never echoed)."""
    return {k: v for k, v in after.items() if k != "messages" and before.get(k, _MISSING) != v}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


# --------------------------------------------------------------------------- entry nodes
def load_context(state: AgentState) -> dict:
    """Reset per-turn fields, set memory defaults and append the user message to the history."""
    return {
        "tools_called": [],
        "tool_calls": [],
        "sources": [],
        "flags": [],
        "order": None,
        "retrieval": None,
        "needs_escalation": False,
        "escalation_reason": None,
        "reply": "",
        "reply_kind": "",
        "reply_vars": {},
        "llm_used": False,
        "started_at": time.perf_counter(),
        "failed_attempts": state.get("failed_attempts", 0),
        "negative_turns": state.get("negative_turns", 0),
        "verified": state.get("verified", False),
        "escalated": state.get("escalated", False),
        "session_tools": state.get("session_tools", []),
        "messages": [{"role": "user", "content": state.get("user_message", ""), "timestamp": _now()}],
    }


def guard_input(state: AgentState) -> dict:
    """Truncate to 2000 chars and strip control characters. Does not decide intent."""
    return {"user_message": sanitize_user_text(state.get("user_message", ""))}


def understand(state: AgentState) -> dict:
    """Extract entities, update memory, score sentiment and classify intent."""
    s: dict = dict(state)
    message = s["user_message"]
    entities = extract_entities(message)
    if "order_id" in entities:
        s["order_id"] = entities["order_id"]
    if "email" in entities:
        s["email"] = entities["email"]
    if entities:
        s["verified"] = False  # a new id/email must be re-verified by the order tool
    sentiment, _ = analyze_sentiment(message)
    negative = sentiment in (Sentiment.negative, Sentiment.angry)
    s["negative_turns"] = s.get("negative_turns", 0) + 1 if negative else 0
    result = classify_intent(message, state)
    s.update(
        entities=entities,
        sentiment=sentiment.value,
        intent=result.intent.value,
        confidence=result.confidence,
        flags=list(result.flags),
    )
    return _delta(state, s)


def route_by_intent(state: AgentState) -> str:
    """Name of the handler node for the classified intent."""
    return {
        Intent.order_status.value: "handle_order_status",
        Intent.return_refund.value: "handle_return",
        Intent.faq_policy.value: "handle_faq",
        Intent.complaint.value: "handle_complaint",
        Intent.human_request.value: "handle_human",
        Intent.out_of_scope.value: "handle_out_of_scope",
    }.get(state.get("intent", ""), "handle_unclear")


# --------------------------------------------------------------------------- order helpers
def _missing_details(s: dict) -> list[str]:
    missing = []
    if not s.get("order_id"):
        missing.append("order number")
    if not s.get("email"):
        missing.append("email")
    return missing


def _lookup_order(s: dict) -> dict:
    """Call get_order_status with remembered id/email; returns the tool result."""
    return call_tool(s, Tool.get_order_status, order_id=s["order_id"], email=s["email"], fault=s.get("fault"))


def _apply_lookup_failure(s: dict, result: dict) -> None:
    """Shared handling for not_found / unavailable results."""
    s["verified"] = False
    if result.get("error") == "not_found":
        s["failed_attempts"] = s.get("failed_attempts", 0) + 1
        s["reply_kind"] = "order_not_found"
        return
    s["reply_kind"] = "tool_unavailable"
    s["needs_escalation"] = True
    s["escalation_reason"] = EscalationReason.tool_failure.value


def _ask_for_details(s: dict, intent: Intent, missing: list[str]) -> None:
    s["reply_kind"] = "ask_order_details"
    s["pending_intent"] = intent.value
    s["reply_vars"] = {"missing": missing}


# --------------------------------------------------------------------------- intent handlers
def handle_order_status(state: AgentState) -> dict:
    """Look up the order and report its status (needs both order id and email)."""
    s: dict = dict(state)
    missing = _missing_details(s)
    if missing:
        _ask_for_details(s, Intent.order_status, missing)
        return _delta(state, s)
    result = _lookup_order(s)
    if result.get("ok"):
        order = result["order"]
        s.update(verified=True, order=order, pending_intent=None, reply_kind="order_status", reply_vars=dict(order))
    else:
        _apply_lookup_failure(s, result)
    return _delta(state, s)


def _create_return_ticket(s: dict, order: dict, priority: TicketPriority) -> dict:
    return call_tool(
        s,
        Tool.create_ticket,
        customer_email=s.get("email"),
        order_id=order["order_id"],
        ticket_type=TicketType.return_request.value,
        priority=priority.value,
        subject=f"Return request for {order['order_id']}",
        description=(
            f"Customer asked to return order {order['order_id']} (delivered {order.get('days_since_delivery')} "
            f"days ago, total {order['total_amount']:.2f} {order['currency']}). Created by SupportPilot."
        ),
        session_id=s.get("session_id"),
    )


def handle_return(state: AgentState) -> dict:
    """Apply the return policy to the customer's order; create a ticket when eligible."""
    s: dict = dict(state)
    missing = _missing_details(s)
    if missing:
        _ask_for_details(s, Intent.return_refund, missing)
        return _delta(state, s)
    result = _lookup_order(s)
    if not result.get("ok"):
        _apply_lookup_failure(s, result)
        return _delta(state, s)
    order = result["order"]
    s.update(verified=True, order=order, pending_intent=None, reply_vars=dict(order))
    status, days = order["status"], order.get("days_since_delivery") or 0
    if status == "delivered" and days <= RETURN_WINDOW_DAYS:
        high_value = order["total_amount"] > HIGH_VALUE_REFUND_THRESHOLD
        ticket = _create_return_ticket(s, order, TicketPriority.high if high_value else TicketPriority.normal)
        if not ticket.get("ok"):
            s["flags"] = [*s.get("flags", []), "ticket_failed"]
            s.update(reply_kind="return_ticket_failed", needs_escalation=True)
            s["escalation_reason"] = EscalationReason.tool_failure.value
            return _delta(state, s)
        s["ticket_id"] = ticket["ticket_id"]
        s["reply_vars"]["ticket_id"] = ticket["ticket_id"]
        if high_value:
            s.update(reply_kind="return_high_value", needs_escalation=True)
            s["escalation_reason"] = EscalationReason.high_value_refund.value
        else:
            s["reply_kind"] = "return_created"
    elif status == "delivered":
        s["reply_kind"] = "return_outside_window"
    elif status in ("placed", "shipped", "delayed"):
        s["reply_kind"] = "return_not_delivered"
    elif status == "cancelled":
        s["reply_kind"] = "return_cancelled"
    else:
        s["reply_kind"] = "return_refund_pending"
    return _delta(state, s)


def _faq_selection(retrieval: dict) -> tuple[str, list[str], list[str]]:
    """Extractive answer from the top hit: (answer text, sources, key phrases)."""
    top = retrieval["hits"][0]
    if top["source_type"] == "faq":
        answer = top["text"].split("\n", 1)[1]
        sources = [top["source_id"], top["related_policy"]]
    else:
        answer = top["text"].split(": ", 1)[-1]
        sources = [top["source_id"]]
    return answer, list(dict.fromkeys(x for x in sources if x)), top["key_phrases"]


def handle_faq(state: AgentState) -> dict:
    """Answer policy/FAQ questions from the knowledge base, or admit the KB does not know."""
    s: dict = dict(state)
    if "repeat_failure" in s.get("flags", []):
        s["failed_attempts"] = s.get("failed_attempts", 0) + 1
        s.update(reply_kind="faq_no_answer", reply_vars={"cause": "repeat"})
        return _delta(state, s)
    result = call_tool(s, Tool.search_kb, query=s["user_message"])
    s.update(retrieval=result, last_faq_question=s["user_message"])
    if result["grounded"]:
        answer, sources, phrases = _faq_selection(result)
        s.update(reply_kind="faq_answer", sources=sources)
        s["reply_vars"] = {"answer": answer, "sources": sources, "must_keep": phrases}
    else:
        s["failed_attempts"] = s.get("failed_attempts", 0) + 1
        s.update(reply_kind="faq_no_answer", sources=[], reply_vars={"cause": "retrieval"})
    return _delta(state, s)


def handle_complaint(state: AgentState) -> dict:
    """Acknowledge the complaint, add order details when known, and request escalation."""
    s: dict = dict(state)
    s["reply_kind"] = "complaint_ack"
    s["reply_vars"] = {}
    if s.get("order_id") and s.get("email"):
        result = _lookup_order(s)
        if result.get("ok"):
            order = result["order"]
            s.update(verified=True, order=order)
            s["reply_vars"] = {"order_id": order["order_id"], "status": order["status"]}
    s["needs_escalation"] = True
    angry = s.get("sentiment") == Sentiment.angry.value
    s["escalation_reason"] = (EscalationReason.angry_customer if angry else EscalationReason.complaint).value
    return _delta(state, s)


def handle_human(state: AgentState) -> dict:
    """Customer asked for a person: hand off immediately."""
    return {
        "reply_kind": "human_handoff",
        "needs_escalation": True,
        "escalation_reason": EscalationReason.human_requested.value,
    }


def handle_out_of_scope(state: AgentState) -> dict:
    """Polite redirect (or injection refusal). No tools, no escalation."""
    injection = "injection" in state.get("flags", [])
    return {"reply_kind": "injection_refusal" if injection else "out_of_scope"}


def handle_unclear(state: AgentState) -> dict:
    """Ask one clarifying question; small-talk does not count as a failed attempt."""
    if "smalltalk" in state.get("flags", []):
        return {"reply_kind": "smalltalk"}
    return {"reply_kind": "unclear", "failed_attempts": state.get("failed_attempts", 0) + 1}


# --------------------------------------------------------------------------- escalation and reply
def maybe_escalate(state: AgentState) -> dict:
    """Create a ticket (if none) and a human escalation when a trigger fires; sticky per session."""
    escalate, reason = should_escalate(state)
    if not escalate or reason is None:
        return {}
    s: dict = dict(state)
    vars_ = dict(s.get("reply_vars") or {})
    if s.get("escalated"):
        vars_.update(already_escalated=True, escalation_id=s.get("escalation_id"), ticket_id=s.get("ticket_id"))
        s["reply_vars"] = vars_
        return _delta(state, s)
    if not s.get("ticket_id"):
        ticket_type, priority = ticket_spec(reason)
        ticket = call_tool(
            s,
            Tool.create_ticket,
            customer_email=s.get("email"),
            order_id=s.get("order_id"),
            ticket_type=ticket_type.value,
            priority=priority.value,
            subject=f"Escalated chat: {reason.value}",
            description=redact_emails(f"Escalated by SupportPilot. Last message: {s['user_message'][:200]}", set()),
            session_id=s.get("session_id"),
        )
        if ticket.get("ok"):
            s["ticket_id"] = ticket["ticket_id"]
        else:
            s["flags"] = [*s.get("flags", []), "ticket_failed"]
    summary = improve_handoff(s, reason.value, build_handoff_summary(s, reason))  # type: ignore[arg-type]
    escalation = call_tool(
        s,
        Tool.escalate_to_human,
        session_id=s["session_id"],
        reason=reason.value,
        summary=summary,
        ticket_id=s.get("ticket_id"),
        customer_email=s.get("email"),
        order_id=s.get("order_id"),
        sentiment=s.get("sentiment", Sentiment.neutral.value),
    )
    if escalation.get("ok"):
        s.update(escalated=True, escalation_id=escalation["escalation_id"])
        vars_.update(escalated_now=True, escalation_id=escalation["escalation_id"], ticket_id=s.get("ticket_id"))
    else:
        s["flags"] = [*s.get("flags", []), "ticket_failed"]
        vars_.update(escalation_failed=True, ticket_id=s.get("ticket_id"))
    s["reply_vars"] = vars_
    return _delta(state, s)


def compose_reply(state: AgentState) -> dict:
    """Render the reply from templates (LLM polish/composition is layered on in agent.polish)."""
    reply = render(state["reply_kind"], state.get("reply_vars") or {}, state)
    text, used = polish_or_keep(state, reply)
    return {"reply": text, "llm_used": used}


def guard_output(state: AgentState) -> dict:
    """Output guard: redact foreign emails, block secrets/SQL, block foreign order ids."""
    return {"reply": guard_reply(state["reply"], state)}


def persist_turn(state: AgentState) -> dict:
    """Store the assistant message, remember the intent and log the turn (masked)."""
    kind = state.get("reply_kind", "")
    tools = state.get("tools_called", [])
    latency_ms = int((time.perf_counter() - state.get("started_at", time.perf_counter())) * 1000)
    log_event(
        "turn",
        session=state.get("session_id"),
        intent=state.get("intent"),
        confidence=state.get("confidence"),
        sentiment=state.get("sentiment"),
        tools=tools,
        escalated=state.get("escalated"),
        customer=mask_email(state.get("email")),
        llm_used=state.get("llm_used"),
        latency_ms=latency_ms,
    )
    return {
        "messages": [{"role": "assistant", "content": state["reply"], "timestamp": _now()}],
        "last_intent": state.get("intent"),
        "pending_intent": state.get("pending_intent") if kind == "ask_order_details" else None,
        "session_tools": sorted({*state.get("session_tools", []), *tools}),
    }
