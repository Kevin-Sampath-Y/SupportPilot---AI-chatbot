"""The agent's tools. Each one wraps the /v1 API or the knowledge base and enforces access control itself.

The LLM chooses WHICH tool to call and with WHAT arguments, but it can never choose WHO it is acting for:
identity is taken from the TurnContext (signed token), a guest email must literally have been typed by the
customer, write actions only ever *prepare* a pending action, and policy verdicts come from the API.
"""

import re
import time
from typing import Any, Literal

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from supportpilot.agent.guardrails import mask_email, redact_emails
from supportpilot.agent.nlu import normalize_order_id
from supportpilot.brain.context import TurnContext, current, new_action_id
from supportpilot.clients.support_api import get_support_client
from supportpilot.constants import HIGH_VALUE_REFUND_THRESHOLD, ORDER_ID_PATTERN
from supportpilot.logging_setup import log_event
from supportpilot.rag.retriever import retrieve

_ORDER_RE = re.compile(r"QC-\d{5}")


def _norm_order_id(raw: str) -> str | None:
    """'qc10001' / 'QC-10001' -> 'QC-10001'; None when it does not look like an order id."""
    found = re.search(ORDER_ID_PATTERN, raw.strip(), re.IGNORECASE)
    return normalize_order_id(found.group(0)) if found else None


def _api(ctx: TurnContext, method: str, path: str, **kw: Any) -> tuple[int, Any]:
    status, body = get_support_client().call(method, path, token=ctx.token, fault=ctx.fault, **kw)
    if status == 0 or status >= 500:
        ctx.tool_failures += 1
    return status, body


def _trim_order(order: dict) -> dict:
    """Order payload the model sees: everything useful, nothing internal."""
    keys = (
        "order_id",
        "status",
        "order_date",
        "shipped_date",
        "delivered_date",
        "expected_delivery_date",
        "carrier",
        "tracking_number",
        "total_amount",
        "currency",
        "delay_reason",
        "days_since_delivery",
        "shipping_address",
        "return_status",
    )
    out = {k: order.get(k) for k in keys if order.get(k) is not None}
    out["items"] = [
        {"product": i["product_name"], "qty": i["quantity"], "unit_price": i["unit_price"]} for i in order["items"]
    ]
    return out


def _remember(ctx: TurnContext, order: dict) -> None:
    ctx.orders_seen[order["order_id"]] = order
    ctx.cards = [c for c in ctx.cards if not (c["type"] == "order" and c["data"]["order_id"] == order["order_id"])]
    ctx.cards.append({"type": "order", "data": order})


# ---- tool implementations ------------------------------------------------------------------------
def lookup_order(order_id: str, email: str | None = None) -> dict:
    """Look up one order. Signed-in customers get their own orders; guests must supply the order's email."""
    ctx = current()
    oid = _norm_order_id(order_id)
    if oid is None:
        return {"ok": False, "error": "invalid_order_id", "hint": "Order ids look like QC-12345."}
    if ctx.verified:
        status, body = _api(ctx, "GET", f"/v1/me/orders/{oid}")
    else:
        mail = (email or ctx.claimed_email or "").strip().lower()
        if not mail:
            return {"ok": False, "error": "email_required", "hint": "Ask the customer for the email on the order."}
        if mail not in ctx.typed_emails and mail != ctx.claimed_email:
            return {"ok": False, "error": "email_not_provided_by_customer"}
        status, body = _api(ctx, "GET", f"/v1/orders/{oid}", params={"email": mail})
        if status == 200:
            ctx.claimed_email = mail
    if status == 200:
        _remember(ctx, body)
        return {"ok": True, "order": _trim_order(body)}
    if status in (404, 422):
        return {"ok": False, "error": "not_found", "hint": "No order matches. Do not say which part was wrong."}
    if status == 401:
        return {"ok": False, "error": "login_required"}
    return {"ok": False, "error": "service_unavailable"}


def list_my_orders(status: str | None = None) -> dict:
    """The signed-in customer's order history (newest first), optionally filtered by status."""
    ctx = current()
    if not ctx.verified:
        return {"ok": False, "error": "login_required", "hint": "Ask the customer to sign in via the sidebar."}
    code, body = _api(ctx, "GET", "/v1/me/orders")
    if code != 200:
        return {"ok": False, "error": "service_unavailable"}
    orders = [o for o in body if not status or o["status"] == status]
    for order in orders:
        ctx.orders_seen[order["order_id"]] = order
    ctx.cards = [c for c in ctx.cards if c["type"] != "order_list"]
    ctx.cards.append({"type": "order_list", "data": orders})
    compact = [
        {
            "order_id": o["order_id"],
            "status": o["status"],
            "order_date": o["order_date"],
            "total_amount": o["total_amount"],
            "items": [i["product_name"] for i in o["items"]],
            "return_status": o.get("return_status"),
        }
        for o in orders
    ]
    return {"ok": True, "count": len(compact), "orders": compact}


def search_knowledge_base(query: str) -> dict:
    """Search QuickCart's FAQ and policy documents."""
    ctx = current()
    result = retrieve(query)
    hits = [h for h in result.hits[:3]]
    for h in hits:
        ctx.kb_texts.append(h.text)
        if h.chunk_id not in ctx.sources:
            ctx.sources.append(h.chunk_id)
    if not result.grounded:
        return {"ok": True, "grounded": False, "note": "No reliable answer in the knowledge base. Do not guess."}
    return {
        "ok": True,
        "grounded": True,
        "excerpts": [{"id": h.chunk_id, "title": h.title, "text": h.text} for h in hits],
    }


def check_return_eligibility(order_id: str, email: str | None = None) -> dict:
    """Deterministic return-policy verdict (window, delivery state, duplicate request, human-review threshold)."""
    ctx = current()
    oid = _norm_order_id(order_id)
    if oid is None:
        return {"ok": False, "error": "invalid_order_id"}
    if ctx.verified:
        status, body = _api(ctx, "GET", f"/v1/me/orders/{oid}/return-eligibility")
    else:
        mail = (email or ctx.claimed_email or "").strip().lower()
        if not mail:
            return {"ok": False, "error": "email_required"}
        if mail not in ctx.typed_emails and mail != ctx.claimed_email:
            return {"ok": False, "error": "email_not_provided_by_customer"}
        status, body = _api(ctx, "GET", f"/v1/orders/{oid}/return-eligibility", params={"email": mail})
    if status == 200:
        ctx.cards.append({"type": "eligibility", "data": body})
        ctx.orders_seen.setdefault(oid, {"order_id": oid, "total_amount": body["refund_amount"]})
        return {"ok": True, **body}
    if status in (404, 422):
        return {"ok": False, "error": "not_found"}
    return {"ok": False, "error": "service_unavailable" if status in (0, 5) or status >= 500 else "login_required"}


def propose_action(kind: str, order_id: str, address: str | None = None, reason: str | None = None) -> dict:
    """PREPARE a cancel / address change / return. Nothing happens until the customer confirms."""
    ctx = current()
    if not ctx.verified:
        return {"ok": False, "error": "login_required", "hint": "Ask the customer to sign in via the sidebar first."}
    oid = _norm_order_id(order_id)
    if oid is None:
        return {"ok": False, "error": "invalid_order_id"}
    if kind not in {"cancel_order", "change_address", "return_order"}:
        return {"ok": False, "error": "unknown_action"}
    status, order = _api(ctx, "GET", f"/v1/me/orders/{oid}")
    if status != 200:
        return {"ok": False, "error": "not_found"}
    _remember(ctx, order)
    params: dict = {}
    if kind == "cancel_order":
        if order["status"] != "placed":
            return {
                "ok": False,
                "error": "not_allowed",
                "status": order["status"],
                "hint": "Only orders that have not shipped can be cancelled. Offer a return after delivery.",
            }
        summary = f"Cancel order {oid} (${order['total_amount']:.2f}) - a full refund follows"
    elif kind == "change_address":
        if order["status"] != "placed":
            return {
                "ok": False,
                "error": "not_allowed",
                "status": order["status"],
                "hint": "The address can only be changed before the order ships.",
            }
        new = re.sub(r"\s+", " ", (address or "")).strip()
        if len(new) < 8 or not re.search(r"\d", new):
            return {"ok": False, "error": "address_incomplete", "hint": "Ask for the full address (street, city, PIN)."}
        params = {"address": new[:200]}
        summary = f"Change the delivery address of {oid} to: {params['address']}"
    else:
        why = re.sub(r"\s+", " ", (reason or "")).strip()
        if len(why) < 3:
            return {"ok": False, "error": "reason_required", "hint": "Ask the customer why they are returning it."}
        code, elig = _api(ctx, "GET", f"/v1/me/orders/{oid}/return-eligibility")
        if code != 200 or not elig.get("eligible"):
            return {"ok": False, "error": "not_allowed", "eligibility": elig if code == 200 else None}
        params = {"reason": why[:200]}
        extra = (
            " It exceeds the high-value threshold, so a human agent must approve it."
            if elig["needs_human_approval"]
            else ""
        )
        summary = f"Start a return for {oid} (refund ${elig['refund_amount']:.2f}). Reason: {params['reason']}.{extra}"
    ctx.pending = {
        "action_id": new_action_id(),
        "kind": kind,
        "order_id": oid,
        "params": params,
        "summary": summary,
        "customer_id": ctx.customer["customer_id"],  # type: ignore[index]
        "needs_human_approval": kind == "return_order" and float(order["total_amount"]) > HIGH_VALUE_REFUND_THRESHOLD,
    }
    ctx.cards.append({"type": "pending_action", "data": ctx.pending})
    return {
        "ok": True,
        "status": "awaiting_customer_confirmation",
        "summary": summary,
        "needs_human_approval": ctx.pending["needs_human_approval"],
        "instruction": "Describe this to the customer and ask them to press Confirm (or reply yes). It is NOT done yet.",
    }


def create_support_ticket(
    ticket_type: Literal["return_request", "refund_request", "complaint", "order_issue", "other"],
    subject: str,
    description: str,
    order_id: str | None = None,
    priority: Literal["low", "normal", "high", "urgent"] = "normal",
) -> dict:
    """Open a follow-up ticket (idempotent within a conversation)."""
    ctx = current()
    if ctx.ticket_id or ctx.prior_ticket_id:
        existing = ctx.ticket_id or ctx.prior_ticket_id
        return {"ok": True, "ticket_id": existing, "note": "A ticket already exists for this conversation."}
    oid = _norm_order_id(order_id) if order_id else None
    payload = {
        "customer_email": ctx.known_email,
        "order_id": oid,
        "ticket_type": ticket_type,
        "priority": priority,
        "subject": redact_emails(subject, set())[:120],
        "description": redact_emails(description, set())[:600],
        "session_id": ctx.session_id,
    }
    status, body = _api(ctx, "POST", "/v1/tickets", json=payload)
    if status == 201:
        ctx.ticket_id = body["ticket_id"]
        ctx.cards.append({"type": "ticket", "data": body})
        return {"ok": True, "ticket_id": body["ticket_id"], "priority": priority}
    return {"ok": False, "error": "service_unavailable"}


def get_ticket_status(ticket_id: str) -> dict:
    """Status of a ticket the customer owns."""
    ctx = current()
    tid = ticket_id.strip().upper()
    status, body = _api(ctx, "GET", f"/v1/tickets/{tid}")
    owner = (body or {}).get("customer_email") if status == 200 else None
    if status != 200 or not ctx.known_email or owner != ctx.known_email:
        return {"ok": False, "error": "not_found", "hint": "Do not reveal whether the ticket exists."}
    ctx.cards.append({"type": "ticket", "data": body})
    return {
        "ok": True,
        "ticket_id": tid,
        "status": body["status"],
        "subject": body["subject"],
        "priority": body["priority"],
    }


def escalate_to_human(
    reason: Literal[
        "human_requested",
        "angry_customer",
        "repeated_failure",
        "low_confidence_kb",
        "high_value_refund",
        "sensitive_topic",
        "tool_failure",
        "complaint",
    ],
    note: str = "",
    order_id: str | None = None,
) -> dict:
    """Hand the conversation to a human agent with a structured summary (idempotent per conversation)."""
    from supportpilot.brain.handoff import perform_escalation

    return perform_escalation(current(), reason, note, order_id)


# ---- registry + audit wrapper --------------------------------------------------------------------
class _LookupArgs(BaseModel):
    order_id: str = Field(description="Order id such as QC-10001 (any case, hyphen optional)")
    email: str | None = Field(
        None, description="Email on the order. Only for guests, and only if the customer typed it."
    )


class _ListArgs(BaseModel):
    status: str | None = Field(
        None, description="Optional filter: placed, shipped, delivered, delayed, cancelled, refund_pending"
    )


class _KbArgs(BaseModel):
    query: str = Field(description="A self-contained search query, e.g. 'return window for delivered items'")


class _EligArgs(BaseModel):
    order_id: str
    email: str | None = Field(None, description="Only for guests who typed the email on the order")


class _ActionArgs(BaseModel):
    kind: Literal["cancel_order", "change_address", "return_order"]
    order_id: str
    address: str | None = Field(None, description="Full new address, required for change_address")
    reason: str | None = Field(None, description="Customer's reason, required for return_order")


class _TicketArgs(BaseModel):
    ticket_type: Literal["return_request", "refund_request", "complaint", "order_issue", "other"]
    subject: str
    description: str = Field(description="What happened and what the customer needs, in 1-3 sentences")
    order_id: str | None = None
    priority: Literal["low", "normal", "high", "urgent"] = "normal"


class _TicketStatusArgs(BaseModel):
    ticket_id: str = Field(description="Ticket id such as TKT-000123")


class _EscalateArgs(BaseModel):
    reason: Literal[
        "human_requested",
        "angry_customer",
        "repeated_failure",
        "low_confidence_kb",
        "high_value_refund",
        "sensitive_topic",
        "tool_failure",
        "complaint",
    ]
    note: str = Field("", description="One or two sentences of extra context for the human agent")
    order_id: str | None = None


def _tool(fn, name: str, description: str, schema: type[BaseModel]) -> StructuredTool:  # noqa: ANN001
    return StructuredTool.from_function(fn, name=name, description=description, args_schema=schema)


TOOLS: dict[str, StructuredTool] = {
    t.name: t
    for t in [
        _tool(
            lookup_order,
            "lookup_order",
            "Look up ONE order: status, items, dates, tracking, amount, return status. "
            "Call it once per order id the customer mentions.",
            _LookupArgs,
        ),
        _tool(
            list_my_orders,
            "list_my_orders",
            "List the signed-in customer's orders (history). Use for 'my orders', "
            "'what did I buy', 'recent orders'. Requires sign-in.",
            _ListArgs,
        ),
        _tool(
            search_knowledge_base,
            "search_knowledge_base",
            "Search QuickCart FAQ + policies (shipping, returns, refunds, "
            "payments, warranty, ...). Use for any policy/how-to question.",
            _KbArgs,
        ),
        _tool(
            check_return_eligibility,
            "check_return_eligibility",
            "Authoritative return/refund policy verdict for an order.",
            _EligArgs,
        ),
        _tool(
            propose_action,
            "propose_action",
            "Prepare cancel_order / change_address / return_order for customer confirmation. "
            "Does NOT execute. Requires sign-in.",
            _ActionArgs,
        ),
        _tool(
            create_support_ticket,
            "create_support_ticket",
            "Open a follow-up ticket for an issue needing back-office work.",
            _TicketArgs,
        ),
        _tool(get_ticket_status, "get_ticket_status", "Status of one of the customer's tickets.", _TicketStatusArgs),
        _tool(
            escalate_to_human,
            "escalate_to_human",
            "Hand the chat to a human agent (creates ticket + escalation).",
            _EscalateArgs,
        ),
    ]
}


def _summarise(name: str, result: dict) -> str:
    if not result.get("ok"):
        return f"error={result.get('error')}"
    if name == "lookup_order":
        return f"status={result['order']['status']}"
    if name == "list_my_orders":
        return f"{result['count']} orders"
    if name == "search_knowledge_base":
        return f"grounded={result['grounded']}"
    if name == "check_return_eligibility":
        return f"eligible={result['eligible']} reason={result['reason_code']}"
    if name == "propose_action":
        return f"awaiting confirmation ({result['summary'][:60]})"
    if name in {"create_support_ticket", "get_ticket_status"}:
        return f"ticket={result.get('ticket_id')}"
    return f"escalation={result.get('escalation_id')}"


def _safe_args(args: dict) -> dict:
    out: dict = {}
    for key, value in args.items():
        if "email" in key:
            out[key] = mask_email(value) if value else None
        elif isinstance(value, str):
            out[key] = redact_emails(value, set())[:80]
        else:
            out[key] = value
    return out


def run_tool(name: str, args: dict) -> dict:
    """Execute a tool by name with audit logging; unknown names and exceptions become error results (never raise)."""
    ctx = current()
    start = time.perf_counter()
    tool = TOOLS.get(name)
    if tool is None:
        result: dict = {"ok": False, "error": "unknown_tool"}
    else:
        try:
            result = tool.invoke(args)
        except Exception as exc:  # noqa: BLE001 - a bad model call must not crash the turn
            result = {"ok": False, "error": "bad_arguments", "detail": type(exc).__name__}
    ms = int((time.perf_counter() - start) * 1000)
    ok = bool(result.get("ok")) and not (name == "search_knowledge_base" and not result.get("grounded"))
    record = {"tool": name, "ok": ok, "args": _safe_args(args), "summary": _summarise(name, result), "latency_ms": ms}
    ctx.records.append(record)
    ctx.results.append((name, dict(args), result))
    log_event("tool_call", session=ctx.session_id, **record)
    return result
