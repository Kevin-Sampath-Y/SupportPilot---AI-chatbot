"""The four agent tools as LangChain StructuredTools, plus `call_tool` (audit + logging wrapper)."""

import time

from langchain_core.tools import StructuredTool
from pydantic import BaseModel

from supportpilot.agent.guardrails import mask_email, redact_emails
from supportpilot.clients.support_api import get_support_client
from supportpilot.constants import Tool
from supportpilot.logging_setup import log_event
from supportpilot.rag.retriever import retrieve
from supportpilot.schemas import EscalationCreate, TicketCreate


class SearchKBArgs(BaseModel):
    """Arguments for search_kb."""

    query: str


class GetOrderStatusArgs(BaseModel):
    """Arguments for get_order_status."""

    order_id: str
    email: str
    fault: str | None = None


class CreateTicketArgs(BaseModel):
    """Arguments for create_ticket."""

    customer_email: str | None = None
    order_id: str | None = None
    ticket_type: str
    priority: str = "normal"
    subject: str
    description: str
    session_id: str | None = None


class EscalateArgs(BaseModel):
    """Arguments for escalate_to_human."""

    session_id: str
    reason: str
    summary: str
    ticket_id: str | None = None
    customer_email: str | None = None
    order_id: str | None = None
    sentiment: str = "neutral"


def search_kb(query: str) -> dict:
    """Search the knowledge base; returns a RetrievalResult dict (hits, grounded, best_score, reason)."""
    return retrieve(query).model_dump()


def get_order_status(order_id: str, email: str, fault: str | None = None) -> dict:
    """Look up an order through the /v1 API; returns an OrderResult dict (ok, order, error)."""
    return get_support_client().get_order(order_id, email, fault).model_dump(mode="json")


def create_ticket(
    customer_email: str | None,
    order_id: str | None,
    ticket_type: str,
    priority: str,
    subject: str,
    description: str,
    session_id: str | None,
) -> dict:
    """Create a ticket via the API. Returns TicketOut fields plus ok=True, or {ok: False, error}."""
    try:
        data = TicketCreate(
            customer_email=customer_email,
            order_id=order_id,
            ticket_type=ticket_type,
            priority=priority,
            subject=subject,
            description=description,
            session_id=session_id,
        )
        return {"ok": True, **get_support_client().create_ticket(data).model_dump(mode="json")}
    except Exception as exc:  # noqa: BLE001 - tool failures must never raise into the graph
        return {"ok": False, "error": type(exc).__name__}


def escalate_to_human(
    session_id: str,
    reason: str,
    summary: str,
    ticket_id: str | None,
    customer_email: str | None,
    order_id: str | None,
    sentiment: str,
) -> dict:
    """Hand the chat to a human via the API. Returns EscalationOut fields plus ok=True, or {ok: False, error}."""
    try:
        data = EscalationCreate(
            session_id=session_id,
            reason=reason,
            summary=summary,
            ticket_id=ticket_id,
            customer_email=customer_email,
            order_id=order_id,
            sentiment=sentiment,
        )
        return {"ok": True, **get_support_client().create_escalation(data).model_dump(mode="json")}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": type(exc).__name__}


TOOLS: dict[Tool, StructuredTool] = {
    Tool.search_kb: StructuredTool.from_function(
        search_kb,
        name="search_kb",
        description="Search the QuickCart FAQ/policy knowledge base.",
        args_schema=SearchKBArgs,
    ),
    Tool.get_order_status: StructuredTool.from_function(
        get_order_status,
        name="get_order_status",
        description="Look up an order by order id and customer email via the support API.",
        args_schema=GetOrderStatusArgs,
    ),
    Tool.create_ticket: StructuredTool.from_function(
        create_ticket,
        name="create_ticket",
        description="Create a support ticket.",
        args_schema=CreateTicketArgs,
    ),
    Tool.escalate_to_human: StructuredTool.from_function(
        escalate_to_human,
        name="escalate_to_human",
        description="Escalate the conversation to a human agent with a hand-off summary.",
        args_schema=EscalateArgs,
    ),
}


def _is_ok(tool: Tool, result: dict) -> bool:
    if tool == Tool.search_kb:
        return bool(result.get("grounded"))
    return bool(result.get("ok"))


def _safe_args(args: dict) -> dict:
    """Audit-safe copy of tool arguments: emails masked, long text truncated."""
    safe: dict = {}
    for key, value in args.items():
        if "email" in key:
            safe[key] = mask_email(value)
        elif isinstance(value, str):
            safe[key] = redact_emails(value, set())[:80]
        else:
            safe[key] = value
    return safe


def _summary(tool: Tool, result: dict) -> str:
    if tool == Tool.search_kb:
        return f"grounded={result.get('grounded')} best_score={result.get('best_score', 0):.2f}"
    if tool == Tool.get_order_status:
        order = result.get("order") or {}
        return f"ok={result.get('ok')} status={order.get('status')} error={result.get('error')}"
    key = "ticket_id" if tool == Tool.create_ticket else "escalation_id"
    return f"ok={result.get('ok')} {key}={result.get(key)} error={result.get('error')}"


def call_tool(state: dict, tool: Tool, **args: object) -> dict:
    """Invoke a tool, record it on `state` (tools_called / tool_calls) and log it. Never raises."""
    start = time.perf_counter()
    try:
        result = TOOLS[tool].invoke(args)
    except Exception as exc:  # noqa: BLE001
        result = {"ok": False, "error": type(exc).__name__}
    ok = _is_ok(tool, result)
    latency_ms = int((time.perf_counter() - start) * 1000)
    record = {"tool": tool.value, "ok": ok, "args": _safe_args(args), "summary": _summary(tool, result)}
    state["tools_called"] = [*state.get("tools_called", []), tool.value]
    state["tool_calls"] = [*state.get("tool_calls", []), record]
    log_event("tool_call", session=state.get("session_id"), latency_ms=latency_ms, **record)
    return result
