"""Single source of truth for escalation triggers and the hand-off summary."""

from supportpilot.agent.guardrails import mask_email, redact_emails
from supportpilot.agent.state import AgentState
from supportpilot.constants import (
    MAX_FAILED_ATTEMPTS,
    NEGATIVE_TURNS_TO_ESCALATE,
    EscalationReason,
    Intent,
    Sentiment,
    TicketPriority,
    TicketType,
)

# Replies that count as the bot failing the customer (only these can trigger the failure-count rule).
FAILURE_KINDS = {"faq_no_answer", "unclear", "order_not_found"}
# Plain successful answers never trigger sentiment/failure escalation.
SUCCESS_KINDS = {"order_status", "faq_answer", "smalltalk"}

NEXT_STEP = {
    EscalationReason.human_requested: "Contact customer and continue the conversation",
    EscalationReason.angry_customer: "Apologise, check carrier status, offer resolution within 1 business day",
    EscalationReason.complaint: "Apologise, check carrier status, offer resolution within 1 business day",
    EscalationReason.repeated_failure: "Answer the unresolved question; consider adding it to the KB",
    EscalationReason.low_confidence_kb: "Answer the unresolved question; consider adding it to the KB",
    EscalationReason.high_value_refund: "Review and decide on the return/refund",
    EscalationReason.tool_failure: "Check order manually and reply to the customer",
    EscalationReason.sensitive_topic: "Review the conversation and contact the customer",
}


def should_escalate(state: AgentState) -> tuple[bool, EscalationReason | None]:
    """Priority: tool failure > human request > angry/complaint > high-value refund > failures > negativity."""
    if state.get("intent") == Intent.out_of_scope.value:
        return False, None
    reason = state.get("escalation_reason")
    if state.get("needs_escalation") and reason:
        return True, EscalationReason(reason)
    if state.get("intent") == Intent.human_request.value:
        return True, EscalationReason.human_requested
    kind = state.get("reply_kind", "")
    if kind in SUCCESS_KINDS:
        return False, None
    if state.get("failed_attempts", 0) >= MAX_FAILED_ATTEMPTS and kind in FAILURE_KINDS:
        cause = (state.get("reply_vars") or {}).get("cause")
        return True, EscalationReason.low_confidence_kb if cause == "retrieval" else EscalationReason.repeated_failure
    if state.get("negative_turns", 0) >= NEGATIVE_TURNS_TO_ESCALATE:
        return True, EscalationReason.angry_customer
    return False, None


def ticket_spec(reason: EscalationReason) -> tuple[TicketType, TicketPriority]:
    """Ticket type/priority to create when an escalation needs a ticket."""
    if reason in (EscalationReason.angry_customer, EscalationReason.complaint):
        return TicketType.complaint, TicketPriority.high
    if reason == EscalationReason.tool_failure:
        return TicketType.order_issue, TicketPriority.high
    if reason == EscalationReason.high_value_refund:
        return TicketType.return_request, TicketPriority.high
    return TicketType.other, TicketPriority.normal


def _clip(text: str, n: int = 200) -> str:
    return redact_emails(text, set())[:n]


def build_handoff_summary(state: AgentState, reason: EscalationReason) -> str:
    """Deterministic hand-off summary (emails masked, no full message bodies beyond 200 chars)."""
    user_msgs = [m["content"] for m in state.get("messages", []) if m.get("role") == "user"]
    issue = next((m for m in user_msgs if len(m.split()) >= 3), user_msgs[0] if user_msgs else "")
    tools = sorted({*state.get("session_tools", []), *state.get("tools_called", [])})
    order = state.get("order") or {}
    sentiment = state.get("sentiment", Sentiment.neutral.value)
    return (
        "HAND-OFF SUMMARY\n"
        f"Session: {state.get('session_id')} | Reason: {reason.value} | Sentiment: {sentiment}\n"
        f"Customer: {mask_email(state.get('email'))} | Order: {state.get('order_id') or 'none'} "
        f"({order.get('status') or 'unknown'})\n"
        f"Issue: {_clip(issue)}\n"
        f'Last customer message: "{_clip(state.get("user_message", ""))}"\n'
        f"Bot actions: tools used = {', '.join(tools) or 'none'}; ticket = {state.get('ticket_id') or 'none'}; "
        f"failed attempts = {state.get('failed_attempts', 0)}\n"
        f"Recommended next step: {NEXT_STEP[reason]}"
    )
