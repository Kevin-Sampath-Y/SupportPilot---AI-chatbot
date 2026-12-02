"""FastAPI dependencies: API-key check, repository, fault header."""

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from supportpilot.api.errors import AppError
from supportpilot.config import get_settings
from supportpilot.db.repository import SupportRepository
from supportpilot.db.session import get_session


def require_api_key(x_api_key: str | None = Header(None)) -> None:
    """Reject requests whose X-API-Key header is missing or wrong."""
    if x_api_key != get_settings().SUPPORT_API_KEY:
        raise AppError(401, "UNAUTHORIZED", "Missing or invalid API key")


def get_repo(session: Session = Depends(get_session)) -> SupportRepository:
    """Repository bound to a request-scoped session."""
    return SupportRepository(session)


def get_fault(x_fault: str | None = Header(None)) -> str | None:
    """Fault-injection header (ignored in prod)."""
    if get_settings().APP_ENV == "prod":
        return None
    return x_fault


def get_customer(
    x_customer_token: str | None = Header(None),
    repo: SupportRepository = Depends(get_repo),
):  # noqa: ANN201
    """Resolve the signed customer token to a Customer or reject with 401."""
    from supportpilot.services.auth import read_token

    customer_id = read_token(x_customer_token) if x_customer_token else None
    customer = repo.get_customer(customer_id) if customer_id else None
    if customer is None:
        raise AppError(401, "LOGIN_REQUIRED", "Please verify your email with a one-time code first")
    return customer


def get_agent(
    x_agent_token: str | None = Header(None),
    repo: SupportRepository = Depends(get_repo),
):  # noqa: ANN201
    """Resolve the signed staff token to an active Agent or reject with 401 (customer tokens never work here)."""
    from supportpilot.services.agent_auth import read_agent_token

    claims = read_agent_token(x_agent_token) if x_agent_token else None
    agent = repo.get_agent(claims["aid"]) if claims else None
    if agent is None or not agent.active:
        raise AppError(401, "AGENT_LOGIN_REQUIRED", "Staff sign-in required")
    return agent


def require_supervisor(agent=Depends(get_agent)):  # noqa: ANN001, ANN201
    """Allow supervisors only."""
    if agent.role != "supervisor":
        raise AppError(403, "FORBIDDEN", "This area is for supervisors")
    return agent
