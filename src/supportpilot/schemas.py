"""Pydantic v2 schemas shared by the API, the agent and the UI."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from supportpilot.constants import (
    EscalationReason,
    Intent,
    OrderStatus,
    Sentiment,
    TicketPriority,
    TicketStatus,
    TicketType,
    Tool,
)


class OrderItemOut(BaseModel):
    """One line item of an order."""

    sku: str
    product_name: str
    quantity: int
    unit_price: float


class OrderOut(BaseModel):
    """Order as returned by the support API."""

    order_id: str
    customer_name: str
    status: OrderStatus
    order_date: date
    shipped_date: date | None = None
    delivered_date: date | None = None
    expected_delivery_date: date | None = None
    carrier: str | None = None
    tracking_number: str | None = None
    total_amount: float
    currency: str
    delay_reason: str | None = None
    days_since_delivery: int | None = None  # computed server-side
    shipping_address: str | None = None
    return_status: str | None = None  # latest return request, if any
    items: list[OrderItemOut]


class TicketCreate(BaseModel):
    """Payload to create a ticket."""

    customer_email: str | None = None
    order_id: str | None = None
    ticket_type: TicketType
    priority: TicketPriority = TicketPriority.normal
    subject: str
    description: str
    session_id: str | None = None


class TicketOut(TicketCreate):
    """Ticket as stored."""

    ticket_id: str
    status: TicketStatus
    created_at: datetime


class EscalationCreate(BaseModel):
    """Payload to escalate a chat to a human."""

    session_id: str
    reason: EscalationReason
    summary: str
    ticket_id: str | None = None
    customer_email: str | None = None
    order_id: str | None = None
    sentiment: Sentiment = Sentiment.neutral


class EscalationOut(EscalationCreate):
    """Escalation as stored."""

    escalation_id: str
    status: str
    created_at: datetime


class ChatRequest(BaseModel):
    """One customer message."""

    session_id: str
    message: str = Field(min_length=1, max_length=2000)
    fault: str | None = None
    customer_token: str | None = None  # signed token from OTP login (v2)
    action: dict | None = None  # {"action_id": ..., "decision": "confirm" | "decline"} from the confirm buttons


class ToolCallRecord(BaseModel):
    """Audit record of one tool call (arguments never contain full emails)."""

    tool: Tool
    ok: bool
    args: dict
    summary: str


class ChatResponse(BaseModel):
    """Agent reply plus diagnostics."""

    session_id: str
    reply: str
    intent: Intent
    confidence: float
    sentiment: Sentiment
    tools_called: list[Tool]
    tool_calls: list[ToolCallRecord]
    sources: list[str]
    escalated: bool
    escalation_id: str | None = None
    ticket_id: str | None = None
    order_id: str | None = None
    failed_attempts: int
    llm_used: bool
    latency_ms: int
    # --- v2 additions (all optional so the v1 contract is unchanged)
    intents: list[str] = Field(default_factory=list)
    cards: list[dict] = Field(default_factory=list)  # structured UI payloads: orders, eligibility, tickets ...
    pending_action: dict | None = None  # action awaiting the customer's confirmation
    engine: str = "rules"  # rules | demo | gemini | gemini->demo
    model: str | None = None
    fact_check: str | None = None
    verified: bool = False
    customer_name: str | None = None
    handoff_active: bool = False  # a human agent has taken over; the bot stays silent


class ChatMessage(BaseModel):
    """A message in the session history."""

    role: Literal["user", "assistant"]
    content: str
    timestamp: datetime
    author: str | None = None  # human agent name when a person wrote the message


class ErrorOut(BaseModel):
    """Uniform API error body."""

    code: str
    message: str


class OtpRequestIn(BaseModel):
    """Ask for a one-time login code."""

    email: str


class OtpVerifyIn(BaseModel):
    """Exchange a code for a customer token."""

    email: str
    code: str


class TokenOut(BaseModel):
    """Issued after a successful OTP verification."""

    token: str
    customer_id: str
    customer_name: str
    email: str


class AddressIn(BaseModel):
    """New shipping address."""

    address: str = Field(min_length=8, max_length=200)


class ReturnIn(BaseModel):
    """Customer return request."""

    reason: str = Field(min_length=2, max_length=200)
    session_id: str | None = None


class ReturnDecisionIn(BaseModel):
    """Human decision on a pending return."""

    approve: bool
    decided_by: str = "agent"
    note: str | None = None


class StatusIn(BaseModel):
    """Status change for tickets / escalations."""

    status: str


__all__ = [
    "AddressIn",
    "OtpRequestIn",
    "OtpVerifyIn",
    "ReturnDecisionIn",
    "ReturnIn",
    "StatusIn",
    "TokenOut",
    "ChatMessage",
    "ChatRequest",
    "ChatResponse",
    "ErrorOut",
    "EscalationCreate",
    "EscalationOut",
    "Intent",
    "OrderItemOut",
    "OrderOut",
    "TicketCreate",
    "TicketOut",
    "TicketStatus",
    "ToolCallRecord",
]
