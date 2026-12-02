"""Ticket endpoints."""

from fastapi import APIRouter, Depends

from supportpilot.api.deps import get_repo, require_api_key
from supportpilot.api.errors import AppError
from supportpilot.db.repository import SupportRepository
from supportpilot.schemas import TicketCreate, TicketOut

router = APIRouter(prefix="/v1/tickets", dependencies=[Depends(require_api_key)])


def to_ticket_out(t) -> TicketOut:  # noqa: ANN001
    """Map an ORM ticket to TicketOut."""
    return TicketOut.model_validate(
        {
            "ticket_id": t.ticket_id,
            "customer_email": t.customer_email,
            "order_id": t.order_id,
            "ticket_type": t.ticket_type,
            "priority": t.priority,
            "status": t.status,
            "subject": t.subject,
            "description": t.description,
            "session_id": t.session_id,
            "created_at": t.created_at,
        }
    )


@router.post("", status_code=201, response_model=TicketOut)
def create_ticket(data: TicketCreate, repo: SupportRepository = Depends(get_repo)) -> TicketOut:
    """Create a support ticket."""
    return to_ticket_out(repo.create_ticket(data))


@router.get("/{ticket_id}", response_model=TicketOut)
def get_ticket(ticket_id: str, repo: SupportRepository = Depends(get_repo)) -> TicketOut:
    """Fetch a ticket by id."""
    ticket = repo.get_ticket(ticket_id)
    if ticket is None:
        raise AppError(404, "TICKET_NOT_FOUND", "Ticket not found")
    return to_ticket_out(ticket)
