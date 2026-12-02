"""Escalation to a human: ticket + escalation + a deterministic, privacy-safe hand-off summary."""

from supportpilot.agent.escalation import NEXT_STEP, ticket_spec
from supportpilot.agent.guardrails import mask_email, redact_emails
from supportpilot.brain.context import TurnContext
from supportpilot.clients.support_api import get_support_client
from supportpilot.constants import EscalationReason


def build_summary(ctx: TurnContext, reason: EscalationReason, note: str, order_id: str | None) -> str:
    """Structured summary for the human agent (emails masked, snippets clipped)."""
    snap = ctx.summary_state
    oid = order_id or next(iter(ctx.orders_seen), None) or snap.get("last_order_id")
    order = ctx.orders_seen.get(oid or "", {})
    issue = next((m for m in snap.get("user_msgs", []) if len(m.split()) >= 3), "")
    who = ctx.customer["full_name"] if ctx.customer else "guest"
    tools = sorted({*snap.get("tools_used", []), *(r["tool"] for r in ctx.records)})
    lines = [
        "HAND-OFF SUMMARY",
        f"Session: {ctx.session_id} | Reason: {reason.value} | Sentiment: {snap.get('sentiment', 'neutral')}",
        f"Customer: {who} ({'verified' if ctx.verified else 'unverified'}, {mask_email(ctx.known_email)})"
        f" | Order: {oid or 'none'} ({order.get('status') or 'unknown'})",
        f"Issue: {redact_emails(issue, set())[:200]}",
        f'Last customer message: "{redact_emails(snap.get("last_user_message", ""), set())[:200]}"',
        f"Bot actions: tools used = {', '.join(tools) or 'none'}; ticket = {ctx.ticket_id or ctx.prior_ticket_id or 'none'}",
    ]
    if note.strip():
        lines.append(f"Agent note: {redact_emails(note, set())[:300]}")
    lines.append(f"Recommended next step: {NEXT_STEP[reason]}")
    return "\n".join(lines)


def perform_escalation(ctx: TurnContext, reason: str, note: str, order_id: str | None) -> dict:
    """Create (once per conversation) a ticket and an escalation. Never raises."""
    from supportpilot.brain.tools import _api, _norm_order_id  # local import: tools imports this module lazily

    existing = ctx.escalation_id or ctx.prior_escalation_id
    if existing:
        return {
            "ok": True,
            "escalation_id": existing,
            "ticket_id": ctx.ticket_id or ctx.prior_ticket_id,
            "note": "Already handed to a human in this conversation.",
        }
    try:
        why = EscalationReason(reason)
    except ValueError:
        why = EscalationReason.sensitive_topic
    oid = _norm_order_id(order_id) if order_id else None
    ticket_id = ctx.ticket_id or ctx.prior_ticket_id
    if not ticket_id:
        ttype, prio = ticket_spec(why)
        status, body = _api(
            ctx,
            "POST",
            "/v1/tickets",
            json={
                "customer_email": ctx.known_email,
                "order_id": oid,
                "ticket_type": ttype.value,
                "priority": prio.value,
                "subject": f"Escalation: {why.value}",
                "description": redact_emails(note or "Escalated by assistant", set())[:500],
                "session_id": ctx.session_id,
            },
        )
        if status == 201:
            ticket_id = body["ticket_id"]
            ctx.ticket_id = ticket_id
    summary = build_summary(ctx, why, note, oid)
    status, body = _api(
        ctx,
        "POST",
        "/v1/escalations",
        json={
            "session_id": ctx.session_id,
            "reason": why.value,
            "summary": summary,
            "ticket_id": ticket_id,
            "customer_email": ctx.known_email,
            "order_id": oid or ctx.summary_state.get("last_order_id"),
            "sentiment": ctx.summary_state.get("sentiment", "neutral"),
        },
    )
    if status == 201:
        ctx.escalation_id = body["escalation_id"]
        ctx.cards.append(
            {
                "type": "escalation",
                "data": {
                    "escalation_id": body["escalation_id"],
                    "reason": why.value,
                    "ticket_id": ticket_id,
                    "status": body["status"],
                },
            }
        )
        return {"ok": True, "escalation_id": body["escalation_id"], "ticket_id": ticket_id, "reason": why.value}
    return {"ok": False, "error": "service_unavailable"}


__all__ = ["build_summary", "perform_escalation", "get_support_client"]
