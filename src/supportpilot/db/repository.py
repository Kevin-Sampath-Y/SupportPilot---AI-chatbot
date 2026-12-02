"""Data-access layer used by the /v1 API routers."""

import json
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from supportpilot.constants import HIGH_VALUE_REFUND_THRESHOLD, RETURN_WINDOW_DAYS
from supportpilot.db.models import Agent, ChatLog, Counter, Customer, Escalation, Order, ReturnRequest, Ticket
from supportpilot.schemas import EscalationCreate, TicketCreate


class LookupStatus(str, Enum):
    """Outcome of an order lookup."""

    OK = "OK"
    NOT_FOUND = "NOT_FOUND"
    EMAIL_MISMATCH = "EMAIL_MISMATCH"


@dataclass
class OrderLookupResult:
    """Result of get_order_for_customer."""

    status: LookupStatus
    order: Order | None = None


class SupportRepository:
    """CRUD operations for orders, tickets and escalations."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_order_for_customer(self, order_id: str, email: str) -> OrderLookupResult:
        """Return the order only when the email matches (case-insensitive, trimmed)."""
        order = self.session.get(Order, order_id)
        if order is None:
            return OrderLookupResult(LookupStatus.NOT_FOUND)
        if order.customer.email.strip().lower() != email.strip().lower():
            return OrderLookupResult(LookupStatus.EMAIL_MISMATCH)
        return OrderLookupResult(LookupStatus.OK, order)

    def _next_id(self, name: str, prefix: str) -> str:
        """Concurrency-safe sequence: UPDATE ... RETURNING on a counters row (works on SQLite and Postgres)."""
        for _ in range(3):
            value = self.session.execute(
                update(Counter).where(Counter.name == name).values(value=Counter.value + 1).returning(Counter.value)
            ).scalar()
            if value is not None:
                return f"{prefix}-{value:06d}"
            try:
                with self.session.begin_nested():
                    self.session.add(Counter(name=name, value=0))
            except IntegrityError:  # another worker created it first; loop and increment
                continue
        raise RuntimeError(f"could not allocate id for {name}")

    def next_ticket_id(self) -> str:
        """Next sequential ticket id, e.g. TKT-000001."""
        return self._next_id("ticket", "TKT")

    def next_escalation_id(self) -> str:
        """Next sequential escalation id, e.g. ESC-000001."""
        return self._next_id("escalation", "ESC")

    def next_return_id(self) -> str:
        """Next sequential return id, e.g. RET-000001."""
        return self._next_id("return", "RET")

    def create_ticket(self, data: TicketCreate) -> Ticket:
        """Persist a new ticket."""
        ticket = Ticket(
            ticket_id=self.next_ticket_id(),
            customer_email=data.customer_email.lower() if data.customer_email else None,
            order_id=data.order_id,
            ticket_type=data.ticket_type.value,
            priority=data.priority.value,
            status="open",
            subject=data.subject,
            description=data.description,
            created_at=datetime.now(),
            session_id=data.session_id,
        )
        self.session.add(ticket)
        self.session.commit()
        return ticket

    def get_ticket(self, ticket_id: str) -> Ticket | None:
        """Fetch a ticket or None."""
        return self.session.get(Ticket, ticket_id)

    def create_escalation(self, data: EscalationCreate) -> Escalation:
        """Persist a new escalation."""
        esc = Escalation(
            escalation_id=self.next_escalation_id(),
            ticket_id=data.ticket_id,
            session_id=data.session_id,
            reason=data.reason.value,
            summary=data.summary,
            customer_email=data.customer_email.lower() if data.customer_email else None,
            order_id=data.order_id,
            sentiment=data.sentiment.value,
            status="pending",
            created_at=datetime.now(),
        )
        self.session.add(esc)
        self.session.commit()
        return esc

    def list_escalations(self, limit: int = 50) -> list[Escalation]:
        """Most recent escalations first."""
        stmt = select(Escalation).order_by(Escalation.escalation_id.desc()).limit(limit)
        return list(self.session.scalars(stmt))

    # ---- staff accounts -----------------------------------------------------------------------
    def get_agent(self, agent_id: str):  # noqa: ANN201
        """Staff account by id."""
        return self.session.get(Agent, agent_id)

    def list_agents(self) -> list[Agent]:
        """All staff accounts."""
        return list(self.session.scalars(select(Agent).order_by(Agent.agent_id)))

    def escalation_dicts(self, limit: int = 50) -> list[dict]:
        """Escalations plus live chat stats (message count, last message time/role) for the agent inbox."""
        out = []
        for e in self.list_escalations(limit):
            last = self.session.scalars(
                select(ChatLog).where(ChatLog.session_id == e.session_id).order_by(ChatLog.id.desc())
            ).first()
            count = self.session.scalar(select(func.count(ChatLog.id)).where(ChatLog.session_id == e.session_id)) or 0
            out.append(
                {
                    "escalation_id": e.escalation_id,
                    "status": e.status,
                    "created_at": e.created_at.isoformat(),
                    "session_id": e.session_id,
                    "reason": e.reason,
                    "summary": e.summary,
                    "ticket_id": e.ticket_id,
                    "customer_email": e.customer_email,
                    "order_id": e.order_id,
                    "sentiment": e.sentiment,
                    "assigned_to": e.assigned_to,
                    "messages": int(count),
                    "last_message_at": last.created_at.isoformat() if last else None,
                    "last_role": last.role if last else None,
                }
            )
        return out

    # ---- customers & orders -------------------------------------------------------------------
    def get_customer_by_email(self, email: str) -> Customer | None:
        """Case-insensitive customer lookup."""
        return self.session.scalar(select(Customer).where(func.lower(Customer.email) == email.strip().lower()))

    def get_customer(self, customer_id: str) -> Customer | None:
        """Fetch a customer by id."""
        return self.session.get(Customer, customer_id)

    def list_orders(self, customer_id: str) -> list[Order]:
        """All orders of a customer, newest first."""
        stmt = (
            select(Order)
            .where(Order.customer_id == customer_id)
            .order_by(Order.order_date.desc(), Order.order_id.desc())
        )
        return list(self.session.scalars(stmt))

    def get_return_for_order(self, order_id: str) -> ReturnRequest | None:
        """Latest non-rejected return request for an order."""
        stmt = (
            select(ReturnRequest)
            .where(ReturnRequest.order_id == order_id, ReturnRequest.status != "rejected")
            .order_by(ReturnRequest.created_at.desc())
        )
        return self.session.scalars(stmt).first()

    # ---- deterministic business rules (the LLM can never override these) -----------------------
    def return_eligibility(self, order: Order) -> dict:
        """Policy engine: 30-day window, delivered only, one request per order, >$100 needs a human."""
        refund = float(order.total_amount)
        base = {
            "order_id": order.order_id,
            "window_days": RETURN_WINDOW_DAYS,
            "refund_amount": refund,
            "high_value_threshold": HIGH_VALUE_REFUND_THRESHOLD,
        }
        days = (date.today() - order.delivered_date).days if order.delivered_date else None
        base["days_since_delivery"] = days
        if order.status == "cancelled":
            return {**base, "eligible": False, "reason_code": "cancelled", "needs_human_approval": False}
        if self.get_return_for_order(order.order_id) is not None or order.status == "refund_pending":
            return {**base, "eligible": False, "reason_code": "already_requested", "needs_human_approval": False}
        if order.status != "delivered" or days is None:
            return {**base, "eligible": False, "reason_code": "not_delivered", "needs_human_approval": False}
        if days > RETURN_WINDOW_DAYS:
            return {**base, "eligible": False, "reason_code": "window_expired", "needs_human_approval": False}
        return {
            **base,
            "eligible": True,
            "reason_code": "ok",
            "days_left": RETURN_WINDOW_DAYS - days,
            "needs_human_approval": refund > HIGH_VALUE_REFUND_THRESHOLD,
        }

    def cancel_order(self, order: Order) -> dict:
        """Cancel an order that has not shipped yet."""
        if order.status != "placed":
            return {"ok": False, "code": "NOT_CANCELLABLE", "status": order.status}
        order.status = "cancelled"
        self.session.commit()
        return {
            "ok": True,
            "order_id": order.order_id,
            "status": order.status,
            "refund_amount": float(order.total_amount),
        }

    def update_address(self, order: Order, address: str) -> dict:
        """Change the shipping address while the order is still 'placed'."""
        if order.status != "placed":
            return {"ok": False, "code": "NOT_EDITABLE", "status": order.status}
        order.shipping_address = address.strip()[:200]
        self.session.commit()
        return {"ok": True, "order_id": order.order_id, "shipping_address": order.shipping_address}

    def create_return(self, order: Order, reason: str, session_id: str | None) -> dict:
        """Create a return. Eligible refunds <= threshold are approved automatically; larger ones wait for a human."""
        check = self.return_eligibility(order)
        if not check["eligible"]:
            return {"ok": False, "code": "NOT_ELIGIBLE", **check}
        needs_human = bool(check["needs_human_approval"])
        ret = ReturnRequest(
            return_id=self.next_return_id(),
            order_id=order.order_id,
            customer_id=order.customer_id,
            reason=reason.strip()[:200] or "not specified",
            refund_amount=Decimal(str(check["refund_amount"])),
            status="pending_approval" if needs_human else "approved",
            session_id=session_id,
            created_at=datetime.now(),
        )
        self.session.add(ret)
        if not needs_human:
            order.status = "refund_pending"
        self.session.commit()
        return {"ok": True, **self.return_dict(ret)}

    def decide_return(self, return_id: str, approve: bool, by: str, note: str | None) -> dict:
        """Human decision on a pending return."""
        ret = self.session.get(ReturnRequest, return_id)
        if ret is None:
            return {"ok": False, "code": "NOT_FOUND"}
        if ret.status != "pending_approval":
            return {"ok": False, "code": "ALREADY_DECIDED", "status": ret.status}
        ret.status = "approved" if approve else "rejected"
        ret.decided_at, ret.decided_by, ret.decision_note = datetime.now(), by, (note or "")[:200] or None
        if approve:
            order = self.session.get(Order, ret.order_id)
            if order is not None:
                order.status = "refund_pending"
        self.session.commit()
        return {"ok": True, **self.return_dict(ret)}

    @staticmethod
    def return_dict(r: ReturnRequest) -> dict:
        """Plain-dict view of a return request."""
        return {
            "return_id": r.return_id,
            "order_id": r.order_id,
            "customer_id": r.customer_id,
            "reason": r.reason,
            "refund_amount": float(r.refund_amount),
            "status": r.status,
            "created_at": r.created_at.isoformat(),
            "decided_by": r.decided_by,
            "decision_note": r.decision_note,
        }

    def list_returns(self, status: str | None = None, limit: int = 50) -> list[ReturnRequest]:
        """Return requests, newest first, optionally filtered by status."""
        stmt = select(ReturnRequest).order_by(ReturnRequest.created_at.desc()).limit(limit)
        if status:
            stmt = stmt.where(ReturnRequest.status == status)
        return list(self.session.scalars(stmt))

    # ---- tickets / escalations lifecycle -------------------------------------------------------
    def set_ticket_status(self, ticket_id: str, status: str) -> Ticket | None:
        """Update a ticket's workflow status."""
        ticket = self.session.get(Ticket, ticket_id)
        if ticket is None:
            return None
        ticket.status = status
        self.session.commit()
        return ticket

    def get_escalation(self, escalation_id: str) -> Escalation | None:
        """Fetch an escalation."""
        return self.session.get(Escalation, escalation_id)

    def set_escalation_status(self, escalation_id: str, status: str, agent: str | None = None) -> Escalation | None:
        """Update an escalation's status (pending -> in_progress -> resolved); `agent` records who is handling it."""
        esc = self.session.get(Escalation, escalation_id)
        if esc is None:
            return None
        esc.status = status
        if agent and status in ("in_progress", "resolved") and not esc.assigned_to:
            esc.assigned_to = agent
        self.session.commit()
        return esc

    def list_tickets(self, limit: int = 50) -> list[Ticket]:
        """Most recent tickets first."""
        return list(self.session.scalars(select(Ticket).order_by(Ticket.ticket_id.desc()).limit(limit)))

    # ---- chat log ------------------------------------------------------------------------------
    def log_message(self, session_id: str, role: str, content: str, meta: dict | None = None) -> None:
        """Append one message to the durable transcript."""
        self.session.add(
            ChatLog(
                session_id=session_id,
                role=role,
                content=content,
                created_at=datetime.now(),
                meta=json.dumps(meta, default=str) if meta else None,
            )
        )
        self.session.commit()

    def chat_history(self, session_id: str, limit: int = 200) -> list[ChatLog]:
        """Transcript of a session, oldest first."""
        stmt = select(ChatLog).where(ChatLog.session_id == session_id).order_by(ChatLog.id).limit(limit)
        return list(self.session.scalars(stmt))

    def recent_sessions(self, limit: int = 30) -> list[dict]:
        """Sessions with their last activity and message count (for the console)."""
        stmt = (
            select(ChatLog.session_id, func.max(ChatLog.created_at), func.count(ChatLog.id))
            .group_by(ChatLog.session_id)
            .order_by(func.max(ChatLog.created_at).desc())
            .limit(limit)
        )
        return [
            {"session_id": r[0], "last_activity": r[1].isoformat(), "messages": r[2]}
            for r in self.session.execute(stmt)
        ]

    def overview(self) -> dict:
        """KPI counts for the console."""

        def count(model, *where):  # noqa: ANN001, ANN202
            return int(self.session.scalar(select(func.count()).select_from(model).where(*where)) or 0)

        return {
            "orders": count(Order),
            "tickets_open": count(Ticket, Ticket.status.in_(["open", "in_progress"])),
            "tickets_total": count(Ticket),
            "escalations_pending": count(Escalation, Escalation.status != "resolved"),
            "escalations_total": count(Escalation),
            "returns_pending": count(ReturnRequest, ReturnRequest.status == "pending_approval"),
            "returns_total": count(ReturnRequest),
            "messages": count(ChatLog),
            "sessions": int(self.session.scalar(select(func.count(func.distinct(ChatLog.session_id)))) or 0),
        }

    def escalation_for_session(self, session_id: str) -> Escalation | None:
        """Latest escalation of a chat session."""
        stmt = select(Escalation).where(Escalation.session_id == session_id).order_by(Escalation.escalation_id.desc())
        return self.session.scalars(stmt).first()
