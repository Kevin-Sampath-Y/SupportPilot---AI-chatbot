"""Human-agent console endpoints: queues, decisions and transcripts."""

import json

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from supportpilot.api.deps import get_agent, get_repo, require_api_key
from supportpilot.api.errors import AppError
from supportpilot.api.routers.tickets import to_ticket_out
from supportpilot.db.repository import SupportRepository
from supportpilot.schemas import ReturnDecisionIn, StatusIn

# Every route here is staff-only: the shared service key AND a signed agent token are required.
router = APIRouter(prefix="/v1", dependencies=[Depends(require_api_key), Depends(get_agent)])


@router.get("/console/overview")
def overview(repo: SupportRepository = Depends(get_repo)) -> dict:
    """KPI counts for the console dashboard."""
    return repo.overview()


@router.get("/console/escalations")
def console_escalations(limit: int = 50, repo: SupportRepository = Depends(get_repo)) -> list[dict]:
    """Escalation inbox with live chat stats (who is handling it, last message, message count)."""
    return repo.escalation_dicts(limit)


@router.get("/console/sessions")
def sessions(repo: SupportRepository = Depends(get_repo)) -> list[dict]:
    """Recent chat sessions."""
    return repo.recent_sessions()


@router.get("/console/sessions/{session_id}")
def transcript(session_id: str, repo: SupportRepository = Depends(get_repo)) -> list[dict]:
    """Full transcript of a session with per-turn metadata."""
    return [
        {
            "role": m.role,
            "content": m.content,
            "at": m.created_at.isoformat(),
            "meta": json.loads(m.meta) if m.meta else {},
        }
        for m in repo.chat_history(session_id)
    ]


@router.get("/tickets")
def list_tickets(limit: int = 50, repo: SupportRepository = Depends(get_repo)) -> list[dict]:
    """Recent tickets."""
    return [to_ticket_out(t).model_dump(mode="json") for t in repo.list_tickets(limit)]


@router.patch("/tickets/{ticket_id}")
def update_ticket(ticket_id: str, body: StatusIn, repo: SupportRepository = Depends(get_repo)) -> dict:
    """Move a ticket through open -> in_progress -> resolved -> closed."""
    if body.status not in {"open", "in_progress", "resolved", "closed"}:
        raise AppError(422, "INVALID_STATUS", "Unknown ticket status")
    ticket = repo.set_ticket_status(ticket_id, body.status)
    if ticket is None:
        raise AppError(404, "TICKET_NOT_FOUND", "Ticket not found")
    return to_ticket_out(ticket).model_dump(mode="json")


@router.patch("/escalations/{escalation_id}")
def update_escalation(
    escalation_id: str,
    body: StatusIn,
    repo: SupportRepository = Depends(get_repo),
    agent=Depends(get_agent),  # noqa: ANN001
) -> dict:
    """Move an escalation through pending -> in_progress -> resolved; the signed-in agent is recorded."""
    if body.status not in {"pending", "in_progress", "resolved"}:
        raise AppError(422, "INVALID_STATUS", "Unknown escalation status")
    esc = repo.set_escalation_status(escalation_id, body.status, agent=agent.display_name)
    if esc is None:
        raise AppError(404, "ESCALATION_NOT_FOUND", "Escalation not found")
    return {"escalation_id": esc.escalation_id, "status": esc.status, "assigned_to": esc.assigned_to}


@router.get("/returns")
def list_returns(status: str | None = None, repo: SupportRepository = Depends(get_repo)) -> list[dict]:
    """Return requests (filter with ?status=pending_approval)."""
    return [repo.return_dict(r) for r in repo.list_returns(status)]


@router.post("/returns/{return_id}/decision")
def decide(
    return_id: str,
    body: ReturnDecisionIn,
    repo: SupportRepository = Depends(get_repo),
    agent=Depends(get_agent),  # noqa: ANN001
) -> dict:
    """Human approves or rejects a high-value return. The decider is the signed-in agent (any `decided_by` in the body is ignored)."""
    result = repo.decide_return(return_id, body.approve, agent.display_name, body.note)
    if not result.get("ok") and result.get("code") == "NOT_FOUND":
        raise AppError(404, "RETURN_NOT_FOUND", "Return not found")
    return result


class _ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


@router.post("/console/sessions/{session_id}/reply")
def human_reply(
    session_id: str,
    body: _ReplyIn,
    repo: SupportRepository = Depends(get_repo),
    agent=Depends(get_agent),  # noqa: ANN001
) -> dict:
    """The signed-in agent writes into the customer's chat; the bot goes quiet until the escalation is resolved."""
    esc = repo.escalation_for_session(session_id)
    if esc is not None and esc.status == "pending":
        repo.set_escalation_status(esc.escalation_id, "in_progress", agent=agent.display_name)
    repo.log_message(session_id, "assistant", body.text, {"agent": agent.display_name, "human": True})
    return {"ok": True, "escalation_id": esc.escalation_id if esc else None}
