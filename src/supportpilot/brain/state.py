"""LangGraph state of the v2 agent. Durable fields persist through the checkpointer (conversation memory)."""

from typing import Annotated, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class BrainState(TypedDict, total=False):
    """Conversation + per-turn working state."""

    # --- input for this turn
    session_id: str
    user_message: str
    token: str | None  # signed customer token; used for this turn only and removed from the checkpoint
    ui_action: dict | None  # {"action_id", "decision": "confirm"|"decline"} from the confirm buttons
    fault: str | None
    turn_key: str
    # --- durable memory
    messages: Annotated[list[BaseMessage], add_messages]  # Human + final AI messages only
    summary: str  # rolling summary of folded-away older turns
    focus_orders: list[str]  # orders discussed (working memory for "it", "that one")
    typed_emails: list[str]
    claimed_email: str | None
    pending_action: dict | None
    ticket_id: str | None
    escalation_id: str | None
    negative_turns: int
    kb_failures: int
    tools_used: list[str]
    # --- per-turn working state
    scratch: list[BaseMessage]  # tool-loop messages of this turn (replaced each turn)
    steps: int
    repairs: int
    blocked: bool
    flags: list[str]
    sentiment: str
    force_reason: str | None
    action_result: dict | None
    action_declined: bool
    problems: list[str]
    draft: str
    # --- outputs
    reply: str
    cards: list[dict]
    tool_calls: list[dict]
    sources: list[str]
    intents: list[str]
    engine: str
    model: str
    fact_check: str
    escalated: bool
    verified: bool
    customer_name: str | None
    new_escalation: bool
