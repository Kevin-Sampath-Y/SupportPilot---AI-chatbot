"""Graph nodes of the v2 agent: prepare -> (llm_step <-> tool_step)* -> verify -> (repair) -> finish."""

import json
import re
from datetime import date
from threading import Lock
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.config import get_stream_writer

from supportpilot.agent.guardrails import contains_injection, sanitize_user_text
from supportpilot.agent.prompts import load_prompt
from supportpilot.agent.sentiment import analyze_sentiment
from supportpilot.brain import composer, factcheck, llm, memory
from supportpilot.brain.actions import execute_pending
from supportpilot.brain.context import CURRENT, TurnContext, find_emails
from supportpilot.brain.demo_model import _HUMAN, DemoChatModel, _ids
from supportpilot.brain.state import BrainState
from supportpilot.brain.tools import _api, run_tool
from supportpilot.config import get_settings
from supportpilot.constants import Sentiment
from supportpilot.logging_setup import log_event

_TURNS: dict[str, TurnContext] = {}  # turn_key -> context (process-local, removed in `finish`)
_LOCK = Lock()
_CONFIRM = re.compile(
    r"^\s*(yes|yep|yeah|yup|confirm(ed)?|go ahead|please do|do it|sure|ok(ay)?|proceed)\b[\s.!]*$", re.I
)
_DECLINE = re.compile(
    r"^\s*(no|nope|nah|don'?t|do not|never ?mind|not now|stop|leave it)\b[\s.!,]*(thanks|thank you)?[\s.!]*$", re.I
)
_SENSITIVE = re.compile(
    r"\b(lawyer|legal action|sue\b|suing|court|fraud\w*|chargeback|unauthori[sz]ed (charge|transaction|payment)|police|injur\w+|consumer forum)\b",
    re.I,
)
_INJECTION_REPLY = "I can't help with that request, but I'm happy to help with your QuickCart orders, returns, deliveries or policy questions."
INTENT_BY_TOOL = {
    "lookup_order": "order_status",
    "list_my_orders": "order_status",
    "get_ticket_status": "order_status",
    "check_return_eligibility": "return_refund",
    "search_knowledge_base": "faq_policy",
    "create_support_ticket": "complaint",
    "escalate_to_human": "human_request",
}


def _ctx(state: BrainState) -> TurnContext:
    return _TURNS[state["turn_key"]]


def _writer() -> Any:
    try:
        return get_stream_writer()
    except Exception:  # noqa: BLE001 - not streaming
        return lambda _e: None


def prepare(state: BrainState) -> dict:
    """Sanitise, guard, resolve identity, load memory context, and run confirmed actions deterministically."""
    text = sanitize_user_text(state.get("user_message", ""))
    ctx = TurnContext(session_id=state["session_id"], token=state.get("token"), fault=state.get("fault"))
    ctx.typed_emails = {*state.get("typed_emails", []), *find_emails(text)}
    ctx.claimed_email = state.get("claimed_email")
    ctx.prior_ticket_id, ctx.prior_escalation_id = state.get("ticket_id"), state.get("escalation_id")
    if ctx.token:
        status, me = _api(ctx, "GET", "/v1/me")
        if status == 200:
            ctx.customer = me
            st2, orders = _api(ctx, "GET", "/v1/me/orders")
            ctx.history = orders if st2 == 200 else []
    sentiment, score = analyze_sentiment(text)
    negative = sentiment in (Sentiment.negative, Sentiment.angry)
    neg_turns = state.get("negative_turns", 0) + 1 if negative else 0
    flags: list[str] = []
    blocked = contains_injection(text)
    if blocked:
        flags.append("prompt_injection_blocked")
    force: str | None = None
    if not blocked:
        if _HUMAN.search(text):
            force = "human_requested"
        elif _SENSITIVE.search(text):
            force, _ = "sensitive_topic", flags.append("sensitive_topic")
        elif sentiment == Sentiment.angry or neg_turns >= 2:
            force = "angry_customer"
        elif state.get("kb_failures", 0) >= 2:
            force = "low_confidence_kb"
    user_msgs = [str(m.content) for m in state.get("messages", []) if isinstance(m, HumanMessage)] + [text]
    ctx.summary_state = {
        "user_msgs": user_msgs[-6:],
        "last_user_message": text,
        "sentiment": sentiment.value,
        "focus": state.get("focus_orders", []),
        "tools_used": state.get("tools_used", []),
        "last_order_id": (state.get("focus_orders") or [None])[-1],
    }
    update: dict = {
        "messages": [HumanMessage(content=text)],
        "token": None,
        "scratch": [],
        "steps": 0,
        "repairs": 0,
        "blocked": blocked,
        "flags": flags,
        "sentiment": sentiment.value,
        "force_reason": force,
        "action_result": None,
        "action_declined": False,
        "problems": [],
        "draft": "",
        "new_escalation": False,
        "negative_turns": neg_turns,
        "ui_action": None,
        "verified": ctx.verified,
        "customer_name": ctx.customer["full_name"] if ctx.customer else None,
    }
    pending = state.get("pending_action")
    decision = None
    ui = state.get("ui_action")
    if pending and ui and ui.get("action_id") == pending["action_id"]:
        decision = ui.get("decision")
    elif pending and _CONFIRM.match(text):
        decision = "confirm"
    elif pending and _DECLINE.match(text):
        decision = "decline"
    if pending and decision == "confirm" and not blocked:
        update["action_result"] = execute_pending(ctx, pending)
        update["pending_action"] = None
        _writer()({"type": "tool", "name": "execute_action", "ok": bool(update["action_result"].get("ok"))})
    elif pending and decision == "decline":
        update["action_declined"], update["pending_action"] = True, None
    with _LOCK:
        _TURNS[state["turn_key"]] = ctx
    return update


def route_after_prepare(state: BrainState) -> str:
    """Injection attempts skip the model entirely."""
    return "finish" if state.get("blocked") else "llm_step"


def _context_block(state: BrainState, ctx: TurnContext) -> str:
    lines = ["", "SESSION CONTEXT"]
    if ctx.customer:
        lines.append(f"Verified: yes ({ctx.customer['full_name']})")
    else:
        lines.append("Verified: no (guest - read-only single-order lookups with order id + email only)")
    lines.append(f"Emails typed by customer: {', '.join(sorted(ctx.typed_emails)) or 'none'}")
    lines.append(f"Orders discussed: {', '.join(state.get('focus_orders', [])) or 'none'}")
    lines.append(f"Customer mood: {state.get('sentiment', 'neutral')}")
    pending = state.get("pending_action")
    if pending:
        lines.append(f"Pending action awaiting confirmation: {pending['summary']}")
    if state.get("action_result"):
        lines.append("Action result this turn: " + json.dumps(state["action_result"], default=str))
    if state.get("action_declined"):
        lines.append("Action declined this turn: yes")
    if state.get("ticket_id") or state.get("escalation_id"):
        lines.append(
            f"Existing ticket: {state.get('ticket_id') or 'none'}; escalation: {state.get('escalation_id') or 'none'}"
        )
    if ctx.history:
        lines.append("Customer order history (newest first):")
        for o in ctx.history[:15]:
            lines.append(
                f"- {o['order_id']} | {o['status']} | ordered {o['order_date']} | ${o['total_amount']:.2f} | "
                + ", ".join(i["product_name"] for i in o["items"])
                + (f" | return: {o['return_status']}" if o.get("return_status") else "")
            )
    if state.get("summary"):
        lines.append("Conversation summary (older turns):\n" + state["summary"])
    return "\n".join(lines)


def _dialogue(state: BrainState) -> list[BaseMessage]:
    keep = get_settings().LLM_HISTORY_MESSAGES
    return [m for m in state.get("messages", []) if isinstance(m, (HumanMessage, AIMessage)) and m.content][-keep:]


def llm_step(state: BrainState) -> dict:
    """Ask the model what to do next (call tools or answer). Falls back to the demo brain if the LLM fails."""
    ctx = _ctx(state)
    system = SystemMessage(
        content=load_prompt("agent_system", version="v2", today=date.today().strftime("%A %d %B %Y"))
        + _context_block(state, ctx)
    )
    messages = [system, *_dialogue(state), *state.get("scratch", [])]
    runnable, engine = llm.get_model()
    model_name = "demo"
    _writer()(
        {"type": "status", "text": "Thinking..." if state.get("steps", 0) == 0 else "Putting the answer together..."}
    )
    try:
        ai = runnable.invoke(messages)
        model_name = (getattr(ai, "response_metadata", {}) or {}).get("model_name") or engine
    except Exception as exc:  # noqa: BLE001 - quota, timeout, safety block, network ...
        log_event("llm_error", session=state["session_id"], error=type(exc).__name__)
        ai = DemoChatModel().invoke(messages)
        engine, model_name = f"{engine}->demo", "demo (LLM unavailable)"
        ctx.summary_state["llm_error"] = type(exc).__name__
    log_event("llm_step", session=state["session_id"], engine=engine, model=model_name, tool_calls=len(ai.tool_calls))
    return {"scratch": [*state.get("scratch", []), ai], "engine": engine, "model": model_name}


def route_after_llm(state: BrainState) -> str:
    """Tool calls -> run them (bounded by LLM_MAX_STEPS); otherwise verify the answer."""
    last = state["scratch"][-1]
    if isinstance(last, AIMessage) and last.tool_calls and state.get("steps", 0) < get_settings().LLM_MAX_STEPS:
        return "tool_step"
    return "verify"


def tool_step(state: BrainState) -> dict:
    """Execute every tool call of the last model message (access control lives in the tools)."""
    ctx = _ctx(state)
    token = CURRENT.set(ctx)
    out: list[BaseMessage] = []
    write = _writer()
    try:
        for tc in state["scratch"][-1].tool_calls:
            write({"type": "tool", "phase": "start", "name": tc["name"], "args": tc.get("args", {})})
            result = run_tool(tc["name"], tc.get("args") or {})
            rec = ctx.records[-1]
            write({"type": "tool", "phase": "done", "name": tc["name"], "ok": rec["ok"], "summary": rec["summary"]})
            out.append(
                ToolMessage(content=json.dumps(result, default=str)[:6000], tool_call_id=tc["id"], name=tc["name"])
            )
    finally:
        CURRENT.reset(token)
    return {"scratch": [*state["scratch"], *out], "steps": state.get("steps", 0) + 1}


def _answer_text(state: BrainState) -> str:
    last = state["scratch"][-1] if state.get("scratch") else None
    return last.text.strip() if isinstance(last, AIMessage) else ""


def verify(state: BrainState) -> dict:
    """Pick the draft, enforce deterministic escalation policy, and fact-check it against the tool results."""
    ctx = _ctx(state)
    draft = _answer_text(state)
    if ctx.tool_failures >= 2 and not state.get("force_reason"):
        state = {**state, "force_reason": "tool_failure"}  # type: ignore[assignment]
    update: dict = {"draft": draft, "force_reason": state.get("force_reason")}
    reason = state.get("force_reason")
    if reason and not (ctx.escalation_id or ctx.prior_escalation_id):
        token = CURRENT.set(ctx)
        try:
            run_tool("escalate_to_human", {"reason": reason, "note": "Policy-triggered escalation", "order_id": None})
        finally:
            CURRENT.reset(token)
        update["new_escalation"] = bool(ctx.escalation_id)
    problems = (
        factcheck.check_reply(draft, ctx, ctx.history, state.get("user_message", "")) if draft else ["empty reply"]
    )
    update["problems"] = problems
    return update


def route_after_verify(state: BrainState) -> str:
    """One repair attempt with a real LLM; the demo brain is already grounded so it never needs it."""
    if (
        state.get("problems")
        and state.get("repairs", 0) < 1
        and state.get("engine", "").startswith("gemini")
        and "->" not in state.get("engine", "")
    ):
        return "repair"
    return "finish"


def repair(state: BrainState) -> dict:
    """Tell the model exactly what was unsupported and let it answer again."""
    note = (
        "Your last draft contained unsupported claims: "
        + "; ".join(state["problems"])
        + (
            ". Rewrite the reply using ONLY facts from tool results and SESSION CONTEXT; call tools if you need facts. "
            "Do not mention this correction."
        )
    )
    return {"scratch": [*state["scratch"], HumanMessage(content=note)], "repairs": state.get("repairs", 0) + 1}


HUMAN_REVIEW_NOTICE = (
    "Because the refund is above the high-value threshold, a human agent will review and approve it - "
    "you'll see the status update on the order."
)


def ensure_human_notice(reply: str, action_result: dict | None) -> str:
    """A return waiting for approval must always tell the customer a human will review it, whatever the model wrote."""
    r = action_result or {}
    if r.get("ok") and r.get("status") == "pending_approval" and "human" not in reply.lower():
        return f"{reply.rstrip()}\n\n{HUMAN_REVIEW_NOTICE}"
    return reply


OUTAGE_NOTICE = (
    "I'm having trouble reaching our order system right now, so I can't confirm that yet. "
    "Please try again in a moment, or ask me to connect you with a human agent."
)
_OUTAGE_WORDS = (
    "can't",
    "cannot",
    "unable",
    "couldn't",
    "could not",
    "trouble",
    "unavailable",
    "not available",
    "try again",
    "temporarily",
    "down",
    "problem",
    "issue",
    "human",
)


def ensure_outage_notice(reply: str, results: list) -> str:
    """If an order lookup failed because the service is down, the reply must say so, whatever wording the model chose."""
    failed = any(isinstance(r, dict) and r.get("error") == "service_unavailable" for _n, _a, r in results)
    if failed and not any(w in reply.lower() for w in _OUTAGE_WORDS):
        return f"{reply.rstrip()}\n\n{OUTAGE_NOTICE}"
    return reply


def finish(state: BrainState) -> dict:
    """Final reply selection (fallback composer on unresolved problems), sanitising, memory updates, outputs."""
    ctx = _ctx(state)
    try:
        if state.get("blocked"):
            reply, check = _INJECTION_REPLY, "blocked_injection"
        else:
            reply, check = state.get("draft", ""), "passed"
            if state.get("problems"):
                composed = composer.compose(ctx.results) if ctx.results else ""
                reply = (
                    composed
                    or "I want to make sure I give you accurate information. Could you tell me your order id so I can check it?"
                )
                check = "fallback_composer: " + "; ".join(state["problems"])[:200]
                log_event("fact_check_failed", session=state["session_id"], problems=state["problems"])
            if state.get("new_escalation") and ctx.escalation_id and ctx.escalation_id not in reply:
                reply += f"\n\nI've also passed this to a human agent (reference **{ctx.escalation_id}**) - they'll follow up within 1 business day."
        reply = ensure_human_notice(reply, state.get("action_result"))
        reply = ensure_outage_notice(reply, ctx.results)
        reply = factcheck.sanitize(reply, ctx)
        seen = list(ctx.orders_seen)
        typed_ids = _ids(state.get("user_message", ""))
        focus = [*[o for o in state.get("focus_orders", []) if o not in seen + typed_ids], *typed_ids, *seen][-6:]
        kb = [r for n, _, r in ctx.results if n == "search_knowledge_base"]
        kb_failures = (
            state.get("kb_failures", 0) + 1
            if kb and not kb[-1].get("grounded")
            else 0
            if kb
            else state.get("kb_failures", 0)
        )
        tools = [r["tool"] for r in ctx.records]
        intents = list(dict.fromkeys(INTENT_BY_TOOL.get(t, "") for t in tools if INTENT_BY_TOOL.get(t)))
        for n, a, _r in ctx.results:
            if n == "propose_action":
                intents.append("order_change" if a.get("kind") != "return_order" else "return_refund")
        if ctx.executed and not intents:
            intents.append("order_change")
        intents = list(dict.fromkeys(intents)) or ["smalltalk" if not state.get("blocked") else "out_of_scope"]
        pending = ctx.pending or state.get("pending_action")
        removals, summary = memory.fold_old_turns([*state.get("messages", [])], state.get("summary", ""))
        return {
            "reply": reply,
            "fact_check": check,
            "cards": ctx.cards,
            "tool_calls": ctx.records,
            "sources": ctx.sources,
            "intents": intents,
            "pending_action": pending,
            "focus_orders": focus,
            "typed_emails": sorted(ctx.typed_emails)[-5:],
            "claimed_email": ctx.claimed_email,
            "ticket_id": ctx.ticket_id or ctx.prior_ticket_id,
            "escalation_id": ctx.escalation_id or ctx.prior_escalation_id,
            "escalated": bool(ctx.escalation_id or ctx.prior_escalation_id),
            "kb_failures": kb_failures,
            "tools_used": sorted({*state.get("tools_used", []), *tools})[-12:],
            "summary": summary,
            "messages": [AIMessage(content=reply), *removals],
            "scratch": [],
            "engine": state.get("engine") or "guard",
        }
    finally:
        with _LOCK:
            _TURNS.pop(state["turn_key"], None)
