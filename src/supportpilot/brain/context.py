"""Per-turn context shared by the tools, the executor and the guards (kept out of the LLM's hands)."""

import re
import uuid
from contextvars import ContextVar
from dataclasses import dataclass, field

from supportpilot.constants import EMAIL_PATTERN


@dataclass
class TurnContext:
    """Everything a tool may need for ONE customer message. Identity comes from here, never from tool arguments."""

    session_id: str
    token: str | None = None  # signed customer token supplied by the UI (never stored in the checkpoint)
    customer: dict | None = None  # {"customer_id", "full_name", "email"} when verified
    typed_emails: set[str] = field(default_factory=set)  # emails the customer actually typed in this session
    claimed_email: str | None = None  # guest email that matched an order lookup
    fault: str | None = None
    # outputs collected during the turn
    records: list[dict] = field(default_factory=list)  # audit trail of tool calls
    results: list[tuple[str, dict, dict]] = field(default_factory=list)  # (tool, args, result) for fact checks
    cards: list[dict] = field(default_factory=list)  # structured UI payloads (orders, actions, tickets ...)
    orders_seen: dict[str, dict] = field(default_factory=dict)  # order_id -> API payload seen this turn
    kb_texts: list[str] = field(default_factory=list)  # excerpts retrieved this turn (for fact checks)
    sources: list[str] = field(default_factory=list)
    executed: list[dict] = field(default_factory=list)  # actions executed this turn (confirmed by the customer)
    pending: dict | None = None  # action prepared this turn, awaiting confirmation
    ticket_id: str | None = None
    escalation_id: str | None = None
    prior_ticket_id: str | None = None
    prior_escalation_id: str | None = None
    tool_failures: int = 0
    history: list[dict] = field(default_factory=list)  # signed-in customer's order history (API payloads)
    summary_state: dict = field(default_factory=dict)  # read-only snapshot used for hand-off summaries

    @property
    def verified(self) -> bool:
        """True when the OTP-verified token resolved to a customer."""
        return self.customer is not None

    @property
    def known_email(self) -> str | None:
        """The email we may associate with created tickets: verified account email, else the matched guest email."""
        return self.customer["email"] if self.customer else self.claimed_email


CURRENT: ContextVar[TurnContext | None] = ContextVar("supportpilot_turn", default=None)


def current() -> TurnContext:
    """The active turn context (raises if a tool is called outside a turn)."""
    ctx = CURRENT.get()
    if ctx is None:
        raise RuntimeError("tool called outside an agent turn")
    return ctx


def find_emails(text: str) -> set[str]:
    """All emails in the text, lower-cased."""
    return {m.lower() for m in re.findall(EMAIL_PATTERN, text)}


def new_action_id() -> str:
    """Short unguessable id for a pending action."""
    return "ACT-" + uuid.uuid4().hex[:8].upper()
