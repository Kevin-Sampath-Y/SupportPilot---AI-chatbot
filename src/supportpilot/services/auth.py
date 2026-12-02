"""Simulated email one-time-password login and stateless signed customer tokens.

Security properties: codes are stored hashed (HMAC-SHA256), expire, are single-use and attempt-limited;
requesting a code answers identically for known and unknown emails (no account enumeration). In non-prod
the code is also kept in a "demo inbox" column so the UI can show the simulated email.
"""

import base64
import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from supportpilot.config import get_settings
from supportpilot.db.models import Customer, OtpCode
from supportpilot.db.repository import SupportRepository


def _hash(email: str, code: str) -> str:
    key = get_settings().AUTH_SECRET.encode()
    return hmac.new(key, f"{email.lower()}|{code}".encode(), hashlib.sha256).hexdigest()


def request_otp(session: Session, email: str) -> None:
    """Create a code for a known customer; silently do nothing for unknown emails."""
    settings = get_settings()
    customer = SupportRepository(session).get_customer_by_email(email)
    if customer is None:
        return
    code = f"{secrets.randbelow(1_000_000):06d}"
    now = datetime.now()
    session.add(
        OtpCode(
            email=customer.email.lower(),
            code_hash=_hash(customer.email, code),
            expires_at=now + timedelta(seconds=settings.OTP_TTL_S),
            created_at=now,
            demo_code=None if settings.APP_ENV == "prod" else code,
        )
    )
    session.commit()


def verify_otp(session: Session, email: str, code: str) -> Customer | None:
    """Return the customer when the code is valid; consumes it. Wrong/expired/over-attempt -> None."""
    settings = get_settings()
    stmt = (
        select(OtpCode)
        .where(OtpCode.email == email.strip().lower(), OtpCode.consumed.is_(False))
        .order_by(OtpCode.id.desc())
    )
    otp = session.scalars(stmt).first()
    if otp is None or otp.expires_at < datetime.now() or otp.attempts >= settings.OTP_MAX_ATTEMPTS:
        return None
    otp.attempts += 1
    if not hmac.compare_digest(otp.code_hash, _hash(email.strip(), code.strip())):
        session.commit()
        return None
    otp.consumed = True
    session.commit()
    return SupportRepository(session).get_customer_by_email(email)


def demo_inbox(session: Session, email: str) -> str | None:
    """Latest unconsumed code for an email (non-prod 'inbox' used by the UI)."""
    if get_settings().APP_ENV == "prod":
        return None
    stmt = (
        select(OtpCode)
        .where(OtpCode.email == email.strip().lower(), OtpCode.consumed.is_(False))
        .order_by(OtpCode.id.desc())
    )
    otp = session.scalars(stmt).first()
    return otp.demo_code if otp and otp.expires_at > datetime.now() else None


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def issue_token(customer: Customer) -> str:
    """Signed, expiring bearer token: base64(payload).hmac."""
    payload = _b64(
        json.dumps({"cid": customer.customer_id, "exp": int(time.time()) + get_settings().TOKEN_TTL_S}).encode()
    )
    sig = hmac.new(get_settings().AUTH_SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def read_token(token: str) -> str | None:
    """Return the customer id for a valid, unexpired token; else None."""
    try:
        payload, sig = token.rsplit(".", 1)
        expected = hmac.new(get_settings().AUTH_SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return data["cid"] if data["exp"] > time.time() else None
    except (ValueError, KeyError, TypeError):
        return None
