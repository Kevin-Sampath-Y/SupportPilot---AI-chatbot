"""OTP login endpoints (simulated email delivery) and the non-prod demo inbox."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from supportpilot.api.deps import require_api_key
from supportpilot.api.errors import AppError
from supportpilot.config import get_settings
from supportpilot.db.session import get_session
from supportpilot.schemas import OtpRequestIn, OtpVerifyIn, TokenOut
from supportpilot.services import auth

router = APIRouter(prefix="/v1", dependencies=[Depends(require_api_key)])


@router.post("/auth/otp/request", status_code=202)
def request_code(body: OtpRequestIn, session: Session = Depends(get_session)) -> dict:
    """Send a code. The answer is identical for known and unknown emails (no account enumeration)."""
    auth.request_otp(session, body.email)
    return {"message": "If that email is registered, a 6-digit code has been sent."}


@router.post("/auth/otp/verify", response_model=TokenOut)
def verify_code(body: OtpVerifyIn, session: Session = Depends(get_session)) -> TokenOut:
    """Exchange a valid code for a signed customer token."""
    customer = auth.verify_otp(session, body.email, body.code)
    if customer is None:
        raise AppError(401, "INVALID_CODE", "That code is invalid or expired")
    return TokenOut(
        token=auth.issue_token(customer),
        customer_id=customer.customer_id,
        customer_name=customer.full_name,
        email=customer.email,
    )


@router.get("/dev/inbox")
def demo_inbox(email: str, session: Session = Depends(get_session)) -> dict:
    """Simulated mailbox for the demo (disabled in prod)."""
    if get_settings().APP_ENV == "prod":
        raise AppError(404, "NOT_FOUND", "Not found")
    return {"email": email, "code": auth.demo_inbox(session, email)}
