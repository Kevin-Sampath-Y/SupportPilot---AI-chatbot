"""LangGraph state shared by all nodes. `messages` and memory fields persist via the checkpointer."""

import operator
from typing import Annotated, TypedDict


class AgentState(TypedDict, total=False):
    """Conversation state. Per-turn fields are reset in `load_context`."""

    # identity / input
    session_id: str
    user_message: str
    fault: str | None
    # memory (persisted across turns)
    messages: Annotated[list[dict], operator.add]
    order_id: str | None
    email: str | None
    verified: bool
    pending_intent: str | None
    last_intent: str | None
    last_faq_question: str | None
    session_tools: list[str]
    failed_attempts: int
    negative_turns: int
    escalated: bool
    escalation_id: str | None
    ticket_id: str | None
    # per-turn
    intent: str
    confidence: float
    sentiment: str
    flags: list[str]
    entities: dict
    tools_called: list[str]
    tool_calls: list[dict]
    sources: list[str]
    order: dict | None
    retrieval: dict | None
    reply_kind: str
    reply_vars: dict
    needs_escalation: bool
    escalation_reason: str | None
    reply: str
    llm_used: bool
    started_at: float
