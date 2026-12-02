"""Staff (human agent) sign-in and team endpoints. Customers never use these."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from supportpilot.api.deps import get_agent, get_repo, require_api_key, require_supervisor
from supportpilot.api.errors import AppError
from supportpilot.config import get_settings
from supportpilot.db.repository import SupportRepository
from supportpilot.services import agent_auth

router = APIRouter(prefix="/v1", dependencies=[Depends(require_api_key)])


class AgentLoginIn(BaseModel):
    """Staff credentials."""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=200)


def _agent_dict(a) -> dict:  # noqa: ANN001
    return {"agent_id": a.agent_id, "username": a.username, "display_name": a.display_name, "role": a.role}


@router.post("/agent/login")
def agent_login(body: AgentLoginIn, repo: SupportRepository = Depends(get_repo)) -> dict:
    """Exchange username + password for a signed agent token (same error for unknown user and wrong password)."""
    agent, reason = agent_auth.login(repo.session, body.username, body.password)
    if agent is None:
        if reason == "locked":
            raise AppError(429, "ACCOUNT_LOCKED", "Too many failed attempts. Try again in a few minutes.")
        raise AppError(401, "INVALID_CREDENTIALS", "Invalid username or password")
    return {
        "token": agent_auth.issue_agent_token(agent),
        "expires_in": get_settings().AGENT_TOKEN_TTL_S,
        "agent": _agent_dict(agent),
    }


@router.get("/agent/me")
def agent_me(agent=Depends(get_agent)) -> dict:  # noqa: ANN001
    """Who the token belongs to (also a cheap 'is my session still valid' check)."""
    return _agent_dict(agent)


@router.get("/agents")
def list_agents(_=Depends(require_supervisor), repo: SupportRepository = Depends(get_repo)) -> list[dict]:  # noqa: ANN001
    """Team list (supervisors only). Never includes password hashes."""
    return [
        {
            **_agent_dict(a),
            "active": a.active,
            "last_login_at": a.last_login_at.isoformat() if a.last_login_at else None,
            "locked": bool(a.locked_until),
        }
        for a in repo.list_agents()
    ]
