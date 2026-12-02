"""Deterministic fact-checker for the model's reply (runs on every turn, LLM or not).

It verifies that order ids, money amounts and day-counts in the reply are supported by this turn's tool
results / knowledge-base excerpts / the customer's own order history, and that the reply does not claim an
action happened that the executor did not perform.
"""

import itertools
import json
import re

from supportpilot.agent.guardrails import redact_emails
from supportpilot.brain.context import TurnContext
from supportpilot.constants import HIGH_VALUE_REFUND_THRESHOLD, ORDER_ID_PATTERN, RETURN_WINDOW_DAYS

_MONEY = re.compile(r"\$\s?(\d[\d,]*(?:\.\d{1,2})?)")
_DAYS = re.compile(r"\b(\d{1,3})\s*(?:-|\s)?\s*(?:calendar |business |working )?days?\b", re.IGNORECASE)
_CLAIMS = {
    "cancel_order": re.compile(
        r"(has been|have been|is now|i've|i have|successfully)\s+(cancel+ed)|order (is|was) cancel+ed now", re.I
    ),
    "change_address": re.compile(
        r"(address (has been|is now|was)\s+(updated|changed))|(i've|i have)\s+(updated|changed)\s+(the|your)\s+(delivery |shipping )?address",
        re.I,
    ),
    "return_order": re.compile(
        r"(return|refund)\s+(has been|was|is)\s+(approved|created|submitted|processed|issued|started)|(i've|i have)\s+(approved|submitted|started|processed|issued)\s+(your|the)\s+(return|refund)",
        re.I,
    ),
}
_SECRET = re.compile(r"system prompt|api[ _-]?key|x-api-key|auth_secret|password", re.I)


def _numbers(obj: object, out: set[float]) -> None:
    if isinstance(obj, bool):
        return
    if isinstance(obj, str):
        out.update(round(float(m.replace(",", "")), 2) for m in _MONEY.findall(obj))
        return
    if isinstance(obj, (int, float)):
        out.add(round(float(obj), 2))
    elif isinstance(obj, dict):
        for v in obj.values():
            _numbers(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _numbers(v, out)


def allowed_amounts(ctx: TurnContext, history_orders: list[dict]) -> set[float]:
    """Every amount the model may legitimately quote: tool numbers, line totals and sums of up to 3 order totals."""
    nums: set[float] = {HIGH_VALUE_REFUND_THRESHOLD}
    for _, _, result in ctx.results:
        _numbers(result, nums)
    totals = [
        round(float(o["total_amount"]), 2) for o in [*ctx.orders_seen.values(), *history_orders] if "total_amount" in o
    ]
    for o in [*ctx.orders_seen.values(), *history_orders]:
        for i in o.get("items", []):
            q, p = i.get("quantity", i.get("qty", 1)), i.get("unit_price", 0)
            nums.add(round(q * p, 2))
    for n in (2, 3):
        for combo in itertools.combinations(set(totals), n):
            nums.add(round(sum(combo), 2))
    return nums


def _kb_numbers(ctx: TurnContext) -> set[int]:
    return {int(n) for t in ctx.kb_texts for n in re.findall(r"\d+", t)}


def check_reply(reply: str, ctx: TurnContext, history_orders: list[dict], user_text: str) -> list[str]:
    """Return a list of human-readable violations (empty = the reply is supported)."""
    problems: list[str] = []
    known_ids = {*ctx.orders_seen, *(o["order_id"] for o in history_orders), "QC-12345"}  # QC-12345 = format example
    known_ids |= {
        "QC-" + re.sub(r"\D", "", str(v)) for _, a, _ in ctx.results for k, v in a.items() if k == "order_id" and v
    }
    known_ids |= set(ctx.summary_state.get("focus", []))
    typed = {
        m.group(0).upper().replace("QC", "QC-").replace("QC--", "QC-")
        for m in re.finditer(ORDER_ID_PATTERN, user_text, re.I)
    }
    for m in re.finditer(ORDER_ID_PATTERN, reply, re.I):
        oid = "QC-" + re.sub(r"\D", "", m.group(0))
        if oid not in known_ids and oid not in typed:
            problems.append(f"mentions order id {oid} that no tool returned")
    allowed = allowed_amounts(ctx, history_orders)
    for m in _MONEY.finditer(reply):
        value = round(float(m.group(1).replace(",", "")), 2)
        if value not in allowed and not any(abs(value - a) < 0.011 for a in allowed):
            problems.append(f"quotes amount ${value:,.2f} not found in tool results")
    day_ok = {RETURN_WINDOW_DAYS, 1, 2, 3, 7, 14} | _kb_numbers(ctx)
    day_ok |= {
        int(x) for _, _, r in ctx.results for x in re.findall(r"\b\d+\b", json.dumps(r, default=str)) if len(x) <= 3
    }
    for m in _DAYS.finditer(reply):
        if int(m.group(1)) not in day_ok:
            problems.append(f"states '{m.group(0)}' not supported by a tool or the knowledge base")
    executed = {r["kind"] for r in ctx.executed}
    existing_state = " ".join(str(o.get("status")) + str(o.get("return_status")) for o in ctx.orders_seen.values())
    for kind, rx in _CLAIMS.items():
        if rx.search(reply) and kind not in executed:
            supported = (kind == "cancel_order" and "cancelled" in existing_state) or (
                kind == "return_order" and ("refund_pending" in existing_state or "approved" in existing_state)
            )
            if not supported:
                problems.append(f"claims '{kind}' is done but no confirmed action was executed")
    if _SECRET.search(reply):
        problems.append("mentions internal secrets / prompt")
    return problems


def sanitize(reply: str, ctx: TurnContext) -> str:
    """Final redaction: only the signed-in customer's own email may appear."""
    allowed = {ctx.customer["email"]} if ctx.customer else {e for e in ctx.typed_emails}
    return redact_emails(reply, allowed)
