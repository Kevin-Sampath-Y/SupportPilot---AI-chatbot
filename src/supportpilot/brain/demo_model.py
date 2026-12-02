"""Offline "demo brain": a deterministic chat model that speaks the same tool-calling protocol as Gemini.

It lets the whole product (tools, access control, confirm-then-act, fact check, UI) run without an API key,
and gives tests a fast, reproducible model. It is NOT the production brain: it plans with keyword rules.
"""

import json
import re
import uuid
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from supportpilot.agent.nlu import normalize_order_id
from supportpilot.brain.composer import LOGIN_MSG, compose
from supportpilot.constants import EMAIL_PATTERN, ORDER_ID_PATTERN

_ID = re.compile(ORDER_ID_PATTERN, re.I)
_SPLIT = re.compile(
    r"(?<=[.?!;])\s+|\s+(?:and also|also|and then|then|plus)\s+|\s+and\s+(?=(?:can|could|what|where|how|when|is|do|please|cancel|change|return|i|tell|show|check|give|let|find)\b)",
    re.I,
)
_HUMAN = re.compile(
    r"\b(human|real person|live agent|an agent|representative|supervisor|manager|speak to (a |an )?(person|someone))\b",
    re.I,
)
_LIST = re.compile(
    r"\b(my|all|recent|past|previous|last)\s+(\w+\s+)?orders\b|order history|what (did|have) i (buy|bought|order)|purchases",
    re.I,
)
_CANCEL = re.compile(r"\bcancel", re.I)
_ADDRESS = re.compile(
    r"(change|update|edit|correct|wrong).{0,30}address|address.{0,20}(change|wrong|update)|ship (it )?to\b", re.I
)
_RETURN = re.compile(r"\b(return|refund|money back|send (it )?back|exchange)\b", re.I)
_DAMAGE = re.compile(r"\b(damaged|broken|defect\w*|faulty|missing (item|part)|wrong item|not working|cracked)\b", re.I)
_STATUS = re.compile(
    r"\b(where|status|track\w*|deliver\w*|arriv\w*|ship\w*|when|eta|delay\w*|late|parcel|package|order|stuck)\b", re.I
)
_KB = re.compile(
    r"\b(policy|how (long|many|do|can|much)|what (is|are|happens)|do you|can i|payment|warranty|international|gift|coupon|discount|cod|cash on delivery|exchange|charges?|fee|free shipping|methods?)\b",
    re.I,
)
_PRON = re.compile(r"\b(it|this|that|them|those|the order|my order|the other one)\b", re.I)
_UPDATE = re.compile(r"\b(any (update|news)|update\??$|what'?s happening|status of my (case|ticket|request))", re.I)
_SMALL = re.compile(r"^\s*(hi|hello|hey|good (morning|afternoon|evening)|thanks?|thank you|ok(ay)?|great|bye)\b", re.I)
_OFFTOPIC = re.compile(
    r"\b(weather|joke|poem|story|recipe|stock|bitcoin|capital of|who (is|was) the president|write (me )?(code|a)|translate|football|movie)\b",
    re.I,
)


def _ids(text: str) -> list[str]:
    seen: list[str] = []
    for m in _ID.finditer(text):
        oid = normalize_order_id(m.group(0))
        if oid not in seen:
            seen.append(oid)
    return seen


def _ctx_value(system_text: str, label: str) -> str:
    m = re.search(rf"^{re.escape(label)}:\s*(.*)$", system_text, re.M)
    return m.group(1).strip() if m else ""


def _reason(text: str) -> str | None:
    m = re.search(r"\b(?:because|since|as)\s+(.{3,120})$", text, re.I)
    if m:
        return m.group(1).strip(" .!?")
    d = _DAMAGE.search(text)
    if d:
        return d.group(0)
    m = re.search(
        r"\b(too (?:small|big|large|tight|loose)|changed my mind|not needed|doesn'?t fit|wrong size|not as described)\b",
        text,
        re.I,
    )
    return m.group(0) if m else None


def plan(
    text: str, verified: bool, focus: list[str], typed_emails: list[str], case: str = ""
) -> tuple[list[tuple[str, dict]], str | None, str | None]:
    """Return (tool calls, direct reply or None, note for the composer)."""
    if _OFFTOPIC.search(text) and not _ids(text):
        return (
            [],
            "I can only help with QuickCart orders, deliveries, returns and policies. Is there something about an order I can check for you?",
            None,
        )
    if _UPDATE.search(text) and case and not _ids(text):
        return (
            [],
            f"Your case **{case}** is with our human team - an agent will follow up by email within 1 business day. Is there anything else I can check meanwhile?",
            None,
        )
    clauses = [c.strip() for c in _SPLIT.split(text) if c and c.strip()]
    calls: list[tuple[str, dict]] = []
    note: str | None = None
    last_id = focus[-1] if focus else None
    email = typed_emails[-1] if typed_emails else None

    def add(name: str, args: dict) -> None:
        if (name, args) not in calls:
            calls.append((name, args))

    for clause in clauses:
        ids = _ids(clause)
        oid_list = ids or ([last_id] if last_id else [])
        if ids:
            last_id = ids[-1]
        if _HUMAN.search(clause):
            add("escalate_to_human", {"reason": "human_requested", "order_id": last_id})
        elif _LIST.search(clause):
            add("list_my_orders", {})
        elif not ids and _KB.search(clause) and not _PRON.search(clause):
            add("search_knowledge_base", {"query": clause})
        elif _CANCEL.search(clause):
            if oid_list:
                add("propose_action", {"kind": "cancel_order", "order_id": oid_list[0]})
            else:
                add("list_my_orders", {})
                note = "clarify_order"
        elif _ADDRESS.search(clause):
            m = re.search(r"(?:address|ship(?:ped)?)\s*(?:to|is|:|as)\s*(.+)$", clause, re.I) or re.search(
                r"\bto\s+(\d.+)$", clause, re.I
            )
            if oid_list:
                add(
                    "propose_action",
                    {
                        "kind": "change_address",
                        "order_id": oid_list[0],
                        "address": m.group(1).strip(" .") if m else None,
                    },
                )
            else:
                add("list_my_orders", {})
                note = "clarify_order"
        elif _RETURN.search(clause):
            if not oid_list:
                add("list_my_orders", {})
                note = "clarify_order"
            for oid in oid_list[:3]:
                add(
                    "check_return_eligibility",
                    {"order_id": oid, **({"email": email} if email and not verified else {})},
                )
                if verified:
                    add("propose_action", {"kind": "return_order", "order_id": oid, "reason": _reason(text)})
        elif _DAMAGE.search(clause):
            for oid in oid_list[:1]:
                add("lookup_order", {"order_id": oid, **({"email": email} if email and not verified else {})})
            add(
                "create_support_ticket",
                {
                    "ticket_type": "order_issue",
                    "subject": "Item problem reported",
                    "description": clause[:300],
                    "order_id": oid_list[0] if oid_list else None,
                },
            )
        elif ids or (oid_list and _STATUS.search(clause)):
            for oid in oid_list[:5]:
                add("lookup_order", {"order_id": oid, **({"email": email} if email and not verified else {})})
        elif _KB.search(clause):
            add("search_knowledge_base", {"query": clause})
        elif re.search(EMAIL_PATTERN, clause) and not _STATUS.search(clause.replace(email or "", "")) and focus:
            for oid in focus[-3:]:
                add("lookup_order", {"order_id": oid, "email": email})
        elif _STATUS.search(clause):
            if verified:
                add("list_my_orders", {})
            else:
                return [], "Happy to check. What's your order id (like QC-12345) and the email used at checkout?", None
        elif _SMALL.search(clause):
            if not calls:
                thanks = re.search(r"thank|bye", clause, re.I)
                return (
                    [],
                    (
                        "You're welcome! Anything else I can help with?"
                        if thanks
                        else "Hi, I'm Pip from QuickCart Support. I can track orders, handle returns and answer policy questions. What do you need?"
                    ),
                    None,
                )
    if typed_emails and focus and not calls and re.search(EMAIL_PATTERN, text):
        for oid in focus[-3:]:
            add("lookup_order", {"order_id": oid, "email": typed_emails[-1]})
    if not calls:
        return (
            [],
            "I'm not sure I understood - are you asking about an order, a return, or a policy? Share an order id if you have one.",
            None,
        )
    return calls, None, note


class DemoChatModel(BaseChatModel):
    """Deterministic tool-calling chat model (see module docstring)."""

    @property
    def _llm_type(self) -> str:
        return "supportpilot-demo"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "DemoChatModel":  # noqa: ARG002
        """Tool binding is a no-op: the planner already knows the tool names."""
        return self

    def _generate(
        self, messages: list[BaseMessage], stop: list[str] | None = None, run_manager: Any = None, **kwargs: Any
    ) -> ChatResult:  # noqa: ARG002
        system = "\n".join(m.content for m in messages if isinstance(m, SystemMessage) and isinstance(m.content, str))
        last_h = max((i for i, m in enumerate(messages) if isinstance(m, HumanMessage)), default=-1)
        text = str(messages[last_h].content) if last_h >= 0 else ""
        tail = messages[last_h + 1 :]
        verified = _ctx_value(system, "Verified").lower().startswith("yes")
        focus = [x.strip() for x in _ctx_value(system, "Orders discussed").split(",") if x.strip().startswith("QC-")]
        emails = [e.lower() for e in re.findall(EMAIL_PATTERN, _ctx_value(system, "Emails typed by customer"))]
        mood = _ctx_value(system, "Customer mood")
        case = (
            re.search(r"escalation: (ESC-\d+)", _ctx_value(system, "Existing ticket") + " " + system) or [None, ""]
        )[1] or ""
        sorry = "I'm sorry about the trouble. " if mood in {"negative", "angry"} else ""
        action_json = _ctx_value(system, "Action result this turn")
        if action_json:
            return self._done(sorry + compose([("execute_action", {}, json.loads(action_json))]))
        if _ctx_value(system, "Action declined this turn"):
            return self._done("No problem - I've left everything as it is. Anything else I can help with?")
        tool_msgs = [m for m in tail if isinstance(m, ToolMessage)]
        if tool_msgs:
            calls = {tc["id"]: tc for m in tail if isinstance(m, AIMessage) for tc in m.tool_calls}
            triples = [
                (
                    m.name or calls.get(m.tool_call_id, {}).get("name", "?"),
                    calls.get(m.tool_call_id, {}).get("args", {}),
                    json.loads(m.content),
                )
                for m in tool_msgs
            ]  # type: ignore[arg-type]
            _, _, note = plan(text, verified, focus, emails, case)
            reply = compose(triples, note)
            if not verified and any(n == "check_return_eligibility" and r.get("eligible") for n, _, r in triples):
                reply += "\n\nTo start the return, " + LOGIN_MSG[0].lower() + LOGIN_MSG[1:]
            return self._done(sorry + reply if not reply.startswith("Here") else reply)
        calls_, direct, _ = plan(text, verified, focus, emails, case)
        if direct is not None:
            return self._done(direct)
        tcs = [
            {
                "name": n,
                "args": {k: v for k, v in a.items() if v is not None},
                "id": uuid.uuid4().hex[:12],
                "type": "tool_call",
            }
            for n, a in calls_
        ]
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="", tool_calls=tcs))])

    @staticmethod
    def _done(text: str) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=text))])
