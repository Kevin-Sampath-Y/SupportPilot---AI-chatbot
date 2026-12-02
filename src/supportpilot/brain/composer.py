"""Deterministic reply composer: turns tool results into a clear, correct answer.

Used by the offline demo brain and as the safe fallback when an LLM reply fails the fact check.
"""

import re

from supportpilot.agent.templates import fmt_date
from supportpilot.constants import RETURN_WINDOW_DAYS

Triple = tuple[str, dict, dict]

LOGIN_MSG = (
    "To see your order history or make changes I need to verify it's you. Please use **Sign in** in the sidebar - "
    "we'll email you a one-time code."
)


def _money(v: float) -> str:
    return f"${float(v):,.2f}"


def _items(order: dict) -> str:
    return ", ".join(f"{i['qty']} x {i['product']}" for i in order.get("items", []))


def order_line(o: dict) -> str:
    """One order, described from its tool payload."""
    st, oid = o["status"], f"**{o['order_id']}**"
    if st == "shipped":
        eta = f", expected {fmt_date(o.get('expected_delivery_date'))}" if o.get("expected_delivery_date") else ""
        trk = f" via {o['carrier']} (tracking {o['tracking_number']})" if o.get("carrier") else ""
        text = f"{oid} is **shipped**{trk}{eta}."
    elif st == "delayed":
        why = f" Reason: {o['delay_reason']}." if o.get("delay_reason") else ""
        text = f"{oid} is **delayed** - it was due {fmt_date(o.get('expected_delivery_date'))}.{why} I'm sorry for the wait."
    elif st == "delivered":
        text = f"{oid} was **delivered** on {fmt_date(o.get('delivered_date'))}."
    elif st == "placed":
        text = f"{oid} is **placed** and being prepared; expected delivery {fmt_date(o.get('expected_delivery_date'))}."
    elif st == "cancelled":
        text = f"{oid} was **cancelled**."
    else:
        text = f"{oid} has a **refund in progress**."
    rs = o.get("return_status")
    if rs == "pending_approval":
        text += " Its return request is waiting for a human agent's approval."
    elif rs == "approved" and st != "refund_pending":
        text += " Its return was approved."
    return f"{text} Items: {_items(o)}. Total {_money(o['total_amount'])}."


def _not_allowed(r: dict) -> str:
    if r.get("eligibility"):
        return _elig_text(r["eligibility"])
    return "That isn't possible for this order right now. " + {
        "shipped": "It has already shipped - once it's delivered you can start a return.",
        "delivered": "It has already been delivered, so it can no longer be changed or cancelled.",
        "cancelled": "It is already cancelled.",
    }.get(r.get("status", ""), "")


def _elig_text(e: dict) -> str:
    oid = f"**{e['order_id']}**"
    if e["eligible"]:
        extra = (
            f" Because the refund is above {_money(e['high_value_threshold'])}, a human agent will review it before it is approved."
            if e["needs_human_approval"]
            else " It qualifies for an automatic approval."
        )
        return (
            f"{oid} is eligible for a return: delivered {e['days_since_delivery']} days ago, inside the "
            f"{e['window_days']}-day window ({e['days_left']} days left). Refund: {_money(e['refund_amount'])}.{extra}"
        )
    why = {
        "window_expired": f"it was delivered {e.get('days_since_delivery')} days ago, outside the {RETURN_WINDOW_DAYS}-day return window",
        "not_delivered": "it hasn't been delivered yet - returns open after delivery (you can cancel it instead if it hasn't shipped)",
        "already_requested": "a return or refund is already in progress",
        "cancelled": "it was cancelled, so there is nothing to return",
    }.get(e["reason_code"], "it doesn't meet the policy")
    return f"{oid} can't be returned: {why}."


def _executed(r: dict) -> str:
    oid, kind = f"**{r['order_id']}**", r["kind"]
    if not r.get("ok"):
        if r.get("code") == "LOGIN_REQUIRED":
            return LOGIN_MSG
        return f"I couldn't complete that for {oid}: " + {
            "NOT_CANCELLABLE": "it has already shipped.",
            "NOT_EDITABLE": "it has already shipped.",
            "NOT_ELIGIBLE": "it no longer meets the return policy.",
        }.get(r.get("code", ""), "the order service is unavailable. Please try again in a moment.")
    if kind == "cancel_order":
        return f"Done - {oid} is **cancelled**. Your refund of {_money(r['refund_amount'])} is on its way."
    if kind == "change_address":
        return f"Done - the delivery address for {oid} is now: {r['shipping_address']}."
    if r["status"] == "pending_approval":
        return (
            f"Your return **{r['return_id']}** for {oid} is submitted ({_money(r['refund_amount'])}). It is above the "
            "high-value threshold, so a human agent will review and approve it - you'll see the status update on the order."
        )
    return f"Your return **{r['return_id']}** for {oid} is **approved** ({_money(r['refund_amount'])} refund)."


def compose(triples: list[Triple], note: str | None = None) -> str:
    """Compose a reply from this turn's tool results. `note` carries planner context (e.g. 'clarify_order')."""
    parts: list[str] = []
    orders_ok = [r["order"] for n, _, r in triples if n == "lookup_order" and r.get("ok")]
    for n, a, r in triples:
        if n == "lookup_order" and not r.get("ok"):
            err = r.get("error")
            oid = a.get("order_id", "that order")
            if err == "email_required":
                parts.append(f"I can look up **{oid}** - which email address is on the order?")
            elif err == "email_not_provided_by_customer":
                parts.append("Please type the email address on the order so I can verify it.")
            elif err == "service_unavailable":
                parts.append("I can't reach the order system right now. I've noted it - please try again shortly.")
            else:
                parts.append(
                    f"I couldn't find an order matching **{oid}** with that email. Please check the order id "
                    "(it looks like QC-12345) and the email you used at checkout."
                )
    mail_missing = [
        a.get("order_id") for n, a, r in triples if n == "lookup_order" and r.get("error") == "email_required"
    ]
    if len(mail_missing) > 1:
        parts = [p for p in parts if "which email address" not in p]
        parts.append(
            "I can look those up ("
            + ", ".join(f"**{o}**" for o in mail_missing)
            + ") - which email address is on the orders?"
        )
    if len(orders_ok) == 1:
        parts.append(order_line(orders_ok[0]))
    elif orders_ok:
        parts.append("Here's where each order stands:\n" + "\n".join(f"- {order_line(o)}" for o in orders_ok))
    for n, _, r in triples:
        if n == "list_my_orders":
            if not r.get("ok"):
                parts.append(
                    LOGIN_MSG if r.get("error") == "login_required" else "I couldn't load your orders right now."
                )
            elif r["count"] == 0:
                parts.append("I don't see any orders on your account yet.")
            else:
                rows = [
                    f"- **{o['order_id']}** - {o['status']}, {fmt_date(o['order_date'])}, {_money(o['total_amount'])} "
                    f"({', '.join(o['items'])})"
                    for o in r["orders"]
                ]
                parts.append(f"You have {r['count']} order(s):\n" + "\n".join(rows))
        elif n == "check_return_eligibility":
            if any(
                m == "propose_action" and q.get("order_id") == a.get("order_id") and x.get("ok") for m, q, x in triples
            ):
                continue  # the proposal already states the policy outcome
            parts.append(
                _elig_text(r)
                if r.get("ok")
                else (
                    LOGIN_MSG
                    if r.get("error") == "login_required"
                    else f"I couldn't check **{a.get('order_id')}** - "
                    + (
                        "which email is on the order?"
                        if r.get("error") == "email_required"
                        else "no matching order was found."
                    )
                )
            )
        elif n == "propose_action":
            if r.get("ok"):
                parts.append(
                    f"Here's what I'll do: {r['summary'].rstrip('.')}.\n\nPlease confirm below - nothing changes until you do."
                )
            elif r.get("error") == "login_required":
                parts.append(LOGIN_MSG)
            elif r.get("error") == "reason_required":
                parts.append(
                    f"Happy to help with a return for **{a.get('order_id')}**. What's the reason (e.g. damaged, wrong item, changed mind)?"
                )
            elif r.get("error") == "address_incomplete":
                parts.append("What's the full new delivery address (street, city and PIN code)?")
            elif r.get("error") == "not_allowed":
                parts.append(_not_allowed(r))
            else:
                parts.append("I couldn't find that order on your account.")
        elif n == "search_knowledge_base":
            if r.get("grounded") and r["excerpts"]:
                body = r["excerpts"][0]["text"].strip()
                first, _, rest = body.partition("\n")
                parts.append(rest.strip() if first.rstrip().endswith("?") and rest.strip() else body)
            else:
                parts.append(
                    "I couldn't find a reliable answer to that in our policies. Would you like me to connect you with a human agent?"
                )
        elif n == "create_support_ticket" and r.get("ok"):
            parts.append(f"I've opened ticket **{r['ticket_id']}** so our team can follow up.")
        elif n == "get_ticket_status":
            parts.append(
                f"Ticket **{r['ticket_id']}** is **{r['status']}** ({r['subject']})."
                if r.get("ok")
                else "I couldn't find that ticket on your account."
            )
        elif n == "escalate_to_human":
            parts.append(
                f"I've passed this to a human agent (reference **{r['escalation_id']}**) with a full summary - they'll follow up within 1 business day."
                if r.get("ok")
                else "A human agent will follow up with you by email."
            )
        elif n == "execute_action":
            parts.append(_executed(r))
    if note == "clarify_order" and not parts:
        parts.append("Which order do you mean? Tell me the order id.")
    return "\n\n".join(p for p in parts if p).strip()


def strip_markdown(text: str) -> str:
    """Plain-text version (for logs and the legacy field)."""
    return re.sub(r"[*_`]", "", text)
