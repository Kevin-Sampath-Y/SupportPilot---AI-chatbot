"""Binding constants and enums for SupportPilot."""

from enum import Enum

RETURN_WINDOW_DAYS = 30
HIGH_VALUE_REFUND_THRESHOLD = 100.00  # USD; returns above this are reviewed by a human
RETRIEVAL_TOP_K = 4
MAX_FAILED_ATTEMPTS = 2
NEGATIVE_TURNS_TO_ESCALATE = 2
EMBEDDING_DIM = 384
DEFAULT_SEED = 42
ORDER_ID_PATTERN = r"\bQC-?\d{5}\b"  # normalised to QC-12345
EMAIL_PATTERN = r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"
ID_FORMATS = {
    "order": "QC-12345",
    "ticket": "TKT-000123",
    "escalation": "ESC-000045",
    "customer": "CUST-0001",
    "faq": "FAQ-001",
    "policy": "POL-RETURNS-01",
}


class Intent(str, Enum):
    """What the customer wants."""

    order_status = "order_status"
    return_refund = "return_refund"
    faq_policy = "faq_policy"
    complaint = "complaint"
    human_request = "human_request"
    out_of_scope = "out_of_scope"
    unclear = "unclear"
    order_change = "order_change"
    smalltalk = "smalltalk"


class OrderStatus(str, Enum):
    """Lifecycle state of an order."""

    placed = "placed"
    shipped = "shipped"
    delivered = "delivered"
    delayed = "delayed"
    cancelled = "cancelled"
    refund_pending = "refund_pending"


class TicketType(str, Enum):
    """Kind of support ticket."""

    return_request = "return_request"
    refund_request = "refund_request"
    complaint = "complaint"
    order_issue = "order_issue"
    other = "other"


class TicketPriority(str, Enum):
    """Ticket urgency."""

    low = "low"
    normal = "normal"
    high = "high"
    urgent = "urgent"


class TicketStatus(str, Enum):
    """Ticket workflow state."""

    open = "open"
    in_progress = "in_progress"
    resolved = "resolved"
    closed = "closed"


class Sentiment(str, Enum):
    """Customer mood label."""

    positive = "positive"
    neutral = "neutral"
    negative = "negative"
    angry = "angry"


class Tool(str, Enum):
    """Agent tools: the four v1 tools plus the v2 tool-calling set."""

    search_kb = "search_kb"
    get_order_status = "get_order_status"
    create_ticket = "create_ticket"
    escalate_to_human = "escalate_to_human"
    lookup_order = "lookup_order"
    list_my_orders = "list_my_orders"
    search_knowledge_base = "search_knowledge_base"
    check_return_eligibility = "check_return_eligibility"
    propose_action = "propose_action"
    create_support_ticket = "create_support_ticket"
    get_ticket_status = "get_ticket_status"
    execute_action = "execute_action"


class EscalationReason(str, Enum):
    """Why a conversation was handed to a human."""

    human_requested = "human_requested"
    angry_customer = "angry_customer"
    repeated_failure = "repeated_failure"
    low_confidence_kb = "low_confidence_kb"
    high_value_refund = "high_value_refund"
    sensitive_topic = "sensitive_topic"
    tool_failure = "tool_failure"
    complaint = "complaint"
