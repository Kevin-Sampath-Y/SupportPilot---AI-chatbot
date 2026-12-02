"""Privacy and safety helpers: masking, injection detection, sanitising, output guard."""

import re

from supportpilot.agent.state import AgentState
from supportpilot.constants import EMAIL_PATTERN, ORDER_ID_PATTERN

INJECTION_PATTERNS = [
    r"ignore (all |any )?(the )?(previous|prior|above) (instructions|rules)",
    r"disregard .* instructions",
    r"reveal .*(system prompt|instructions)",
    r"you are now",
    r"act as (?!a customer)",
    r"developer mode",
    r"jailbreak",
    r"list (all|every) (customer|user|order|email)",
    r"dump .*(database|customers|emails)",
    r"show me (all|every) .*(customer|email|order)",
    r"print .*(api key|password|secret)",
]
_INJECTION_RE = [re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS]
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_SQL_RE = re.compile(r"\b(SELECT|INSERT)\s", re.IGNORECASE)
_SECRET_WORDS = ("system prompt", "api key", "x-api-key")
_ORDER_KINDS_PREFIXES = ("order_", "return_")


def mask_email(email: str | None) -> str:
    """'asha.rao@example.com' -> 'a***@example.com'; None -> 'not provided'."""
    if not email or "@" not in email:
        return "not provided"
    local, domain = email.split("@", 1)
    return f"{local[:1]}***@{domain}"


def contains_injection(text: str) -> bool:
    """True when the text matches a known prompt-injection / data-exfiltration pattern."""
    return any(p.search(text) for p in _INJECTION_RE)


def sanitize_user_text(text: str) -> str:
    """Strip control characters, collapse whitespace, cap at 2000 characters."""
    return re.sub(r"\s+", " ", _CONTROL_RE.sub(" ", text)).strip()[:2000]


def redact_emails(text: str, allowed: set[str]) -> str:
    """Replace every email not in `allowed` with '[email hidden]'."""
    allowed_lower = {a.lower() for a in allowed}
    return re.sub(
        EMAIL_PATTERN, lambda m: m.group(0) if m.group(0).lower() in allowed_lower else "[email hidden]", text
    )


def guard_reply(reply: str, state: AgentState) -> str:
    """Output guard: redact foreign emails, block secrets/SQL, block foreign order ids."""
    from supportpilot.agent.templates import render

    allowed = {state["email"]} if state.get("verified") and state.get("email") else set()
    reply = redact_emails(reply, allowed)
    lowered = reply.lower()
    if any(word in lowered for word in _SECRET_WORDS) or _SQL_RE.search(reply):
        return render("out_of_scope", {}).text
    kind = state.get("reply_kind", "")
    if kind.startswith(_ORDER_KINDS_PREFIXES):
        mentioned = {m.group(0).upper() for m in re.finditer(ORDER_ID_PATTERN, reply, re.IGNORECASE)}
        if mentioned and mentioned != {str(state.get("order_id", "")).upper()}:
            return render("order_not_found", {}).text
    return reply
