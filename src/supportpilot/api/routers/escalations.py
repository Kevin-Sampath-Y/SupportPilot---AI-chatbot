"""Escalation endpoints."""

from fastapi import APIRouter, Depends

from supportpilot.api.deps import get_repo, require_api_key
from supportpilot.api.errors import AppError
from supportpilot.db.repository import SupportRepository
from supportpilot.schemas import EscalationCreate, EscalationOut

router = APIRouter(prefix="/v1/escalations", dependencies=[Depends(require_api_key)])


def to_escalation_out(e) -> EscalationOut:  # noqa: ANN001
    """Map an ORM escalation to EscalationOut."""
    return EscalationOut.model_validate(
        {
            "escalation_id": e.escalation_id,
            "status": e.status,
            "created_at": e.created_at,
            "session_id": e.session_id,
            "reason": e.reason,
            "summary": e.summary,
            "ticket_id": e.ticket_id,
            "customer_email": e.customer_email,
            "order_id": e.order_id,
            "sentiment": e.sentiment,
        }
    )


@router.post("", status_code=201, response_model=EscalationOut)
def create_escalation(data: EscalationCreate, repo: SupportRepository = Depends(get_repo)) -> EscalationOut:
    """Create an escalation (404 if the referenced ticket is unknown)."""
    if data.ticket_id and repo.get_ticket(data.ticket_id) is None:
        raise AppError(404, "TICKET_NOT_FOUND", "Ticket not found")
    return to_escalation_out(repo.create_escalation(data))


@router.get("", response_model=list[EscalationOut])
def list_escalations(limit: int = 50, repo: SupportRepository = Depends(get_repo)) -> list[EscalationOut]:
    """List recent escalations."""
    return [to_escalation_out(e) for e in repo.list_escalations(limit)]


@router.get("/{escalation_id}", response_model=EscalationOut)
def get_escalation(escalation_id: str, repo: SupportRepository = Depends(get_repo)) -> EscalationOut:
    """Fetch one escalation (status shows whether a human has picked it up)."""
    esc = repo.get_escalation(escalation_id)
    if esc is None:
        raise AppError(404, "ESCALATION_NOT_FOUND", "Escalation not found")
    return to_escalation_out(esc)
