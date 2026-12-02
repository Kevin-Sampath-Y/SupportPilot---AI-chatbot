"""Deterministic executor for customer-confirmed actions. The LLM is never involved in the execution itself."""

from supportpilot.brain.context import TurnContext
from supportpilot.brain.tools import _api
from supportpilot.logging_setup import log_event


def execute_pending(ctx: TurnContext, pending: dict) -> dict:
    """Run a confirmed action with the customer's own token. Re-checks that the identity still matches."""
    if not ctx.verified or ctx.customer["customer_id"] != pending.get("customer_id"):  # type: ignore[index]
        result: dict = {"ok": False, "code": "LOGIN_REQUIRED"}
    else:
        oid, kind = pending["order_id"], pending["kind"]
        if kind == "cancel_order":
            status, body = _api(ctx, "POST", f"/v1/me/orders/{oid}/cancel")
        elif kind == "change_address":
            status, body = _api(
                ctx, "PATCH", f"/v1/me/orders/{oid}/address", json={"address": pending["params"]["address"]}
            )
        else:
            status, body = _api(
                ctx,
                "POST",
                f"/v1/me/orders/{oid}/return",
                json={"reason": pending["params"]["reason"], "session_id": ctx.session_id},
            )
        result = body if status == 200 else {"ok": False, "code": "SERVICE_UNAVAILABLE"}
    result = {**result, "kind": pending["kind"], "order_id": pending["order_id"]}
    record = {
        "tool": "execute_action",
        "ok": bool(result.get("ok")),
        "args": {
            "kind": pending["kind"],
            "order_id": pending["order_id"],
            "action_id": pending["action_id"],
            "confirmed_by": "customer",
        },
        "summary": f"ok={result.get('ok')}",
        "latency_ms": 0,
    }
    ctx.records.append(record)
    ctx.results.append(("execute_action", {"kind": pending["kind"]}, result))
    log_event("tool_call", session=ctx.session_id, **record)
    if result.get("ok"):
        ctx.executed.append(result)
    ctx.cards.append({"type": "action_result", "data": result})
    return result
