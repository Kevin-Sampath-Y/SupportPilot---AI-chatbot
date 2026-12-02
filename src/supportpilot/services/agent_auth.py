"""Staff (human agent) authentication: salted scrypt passwords, lockout, and signed role-bearing tokens.

Agent tokens are a different token type from customer tokens (`typ` = "agent"), so one can never be used in
place of the other. Roles: `agent` (work the queue) and `supervisor` (also sees the team page).
"""

import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from supportpilot.config import get_settings
from supportpilot.db.models import Agent
from supportpilot.services.auth import _b64

ROLES = ("agent", "supervisor")
_N, _R, _P = 2**14, 8, 1
_DUMMY_HASH = ""


def hash_password(password: str) -> str:
    """scrypt$N$r$p$salt$hash (hex). A new random salt every time."""
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """Constant-time check of a password against a stored hash."""
    try:
        _, n, r, p, salt, digest = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(got.hex(), digest)
    except (ValueError, TypeError):
        return False


def create_agent(session: Session, agent_id: str, username: str, display_name: str, role: str, password: str) -> Agent:
    """Add a staff account (role must be agent or supervisor)."""
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    agent = Agent(
        agent_id=agent_id,
        username=username.strip().lower(),
        display_name=display_name,
        role=role,
        password_hash=hash_password(password),
        active=True,
        created_at=datetime.now(),
    )
    session.add(agent)
    session.commit()
    return agent


def login(session: Session, username: str, password: str) -> tuple[Agent | None, str]:
    """Return (agent, "ok") or (None, reason). reason is "invalid" or "locked" (shown generically by the API)."""
    global _DUMMY_HASH
    settings = get_settings()
    agent = session.scalar(select(Agent).where(Agent.username == username.strip().lower()))
    if agent is None or not agent.active:
        _DUMMY_HASH = _DUMMY_HASH or hash_password("dummy")  # equalise timing for unknown users
        verify_password(password, _DUMMY_HASH)
        return None, "invalid"
    now = datetime.now()
    if agent.locked_until and agent.locked_until > now:
        return None, "locked"
    if not verify_password(password, agent.password_hash):
        agent.failed_attempts += 1
        if agent.failed_attempts >= settings.AGENT_MAX_ATTEMPTS:
            agent.locked_until = now + timedelta(seconds=settings.AGENT_LOCK_S)
            agent.failed_attempts = 0
        session.commit()
        return None, "invalid"
    agent.failed_attempts, agent.locked_until, agent.last_login_at = 0, None, now
    session.commit()
    return agent, "ok"


def _sign(payload: str) -> str:
    return hmac.new(get_settings().AUTH_SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()


def issue_agent_token(agent: Agent) -> str:
    """Signed, expiring bearer token carrying the agent id and role."""
    body = {
        "typ": "agent",
        "aid": agent.agent_id,
        "role": agent.role,
        "exp": int(time.time()) + get_settings().AGENT_TOKEN_TTL_S,
    }
    payload = _b64(json.dumps(body).encode())
    return f"{payload}.{_sign(payload)}"


def read_agent_token(token: str) -> dict | None:
    """Return the token claims for a valid, unexpired AGENT token; customer tokens and junk give None."""
    import base64

    try:
        payload, sig = token.rsplit(".", 1)
        if not hmac.compare_digest(sig, _sign(payload)):
            return None
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if data.get("typ") != "agent" or data["exp"] <= time.time():
            return None
        return data
    except (ValueError, KeyError, TypeError):
        return None
