"""Optional LLM layer (FAQ composition, tone polish, hand-off summary) with strict validators.

Every function returns the deterministic output unless the model output passes validation.
"""

import json
import re

from supportpilot.agent import llm
from supportpilot.agent.prompts import load_prompt
from supportpilot.agent.state import AgentState
from supportpilot.agent.templates import Reply
from supportpilot.constants import EMAIL_PATTERN

POLISH_KINDS = {
    "order_status",
    "faq_no_answer",
    "return_created",
    "return_outside_window",
    "return_not_delivered",
    "ask_order_details",
    "smalltalk",
}
STATUS_WORDS = ("placed", "shipped", "delivered", "delayed", "cancelled", "refund")
_ID_RE = re.compile(r"\b(?:QC-\d{5}|TKT-\d{6}|ESC-\d{6})\b")
_NUM_RE = re.compile(r"\d+(?:\.\d+)?")


def valid_faq_answer(text: str, excerpts: str, key_phrases: list[str]) -> bool:
    """Accept only grounded answers: key phrase(s) present, no new digits, <= 600 chars."""
    if not text or text.strip() == "NO_ANSWER" or len(text) > 600:
        return False
    lowered = text.lower()
    phrases = [p.lower() for p in key_phrases]
    if phrases and not (
        all(p in lowered for p in phrases) if len(phrases) == 1 else any(p in lowered for p in phrases)
    ):
        return False
    return set(_NUM_RE.findall(text)) <= set(_NUM_RE.findall(excerpts))


def valid_polish(original: str, polished: str, must_keep: list[str]) -> bool:
    """Accept a tone rewrite only if every fact of the original survives and nothing new appears."""
    if not polished or len(polished) > 1.6 * len(original) or re.search(EMAIL_PATTERN, polished):
        return False
    low, orig_low = polished.lower(), original.lower()
    if any(k.lower() not in low for k in must_keep):
        return False
    if any(i not in polished for i in _ID_RE.findall(original)):
        return False
    if any(n not in polished for n in _NUM_RE.findall(original)):
        return False
    return all(w in low for w in STATUS_WORDS if w in orig_low) and not any(
        w in low and w not in orig_low for w in STATUS_WORDS
    )


def valid_handoff(text: str, order_id: str | None, ticket_id: str | None, reason: str) -> bool:
    """Hand-off must mention order id (if known), ticket id (if any) and the reason; no emails."""
    if not text or re.search(EMAIL_PATTERN, text):
        return False
    low = text.lower()
    reason_text = reason.replace("_", " ").lower()
    return (
        (not order_id or order_id in text)
        and (not ticket_id or ticket_id in text)
        and (reason.lower() in low or reason_text in low)
    )


def _compose_faq(state: AgentState, reply: Reply) -> str | None:
    hits = (state.get("retrieval") or {}).get("hits") or []
    if not hits or not llm.llm_enabled():
        return None
    top = hits[0]
    # Policy chunks carry no key_phrases, so require their own numeric facts (e.g. "30 days") instead.
    phrases = top["key_phrases"] or [
        m.group(0) for m in re.finditer(r"\d+(?:\s+to\s+\d+)?\s+[a-z]+(?:\s+days)?", top["text"])
    ]
    if not phrases:
        return None
    excerpts = "\n".join(h["text"] for h in hits[:3])
    system = load_prompt("faq_answer", excerpts=excerpts, message=state["user_message"])
    out = llm.llm_invoke("faq_answer", system, state["user_message"])
    if out and valid_faq_answer(out, excerpts, phrases):
        sources = ", ".join(state.get("sources", []))
        return f"{out}\n\nSources: {sources}" if sources else out
    return None


def polish_or_keep(state: AgentState, reply: Reply) -> tuple[str, bool]:
    """Return (text, llm_used). Falls back to the template text on any rejection."""
    kind = state.get("reply_kind", "")
    if not llm.llm_enabled():
        return reply.text, False
    if kind == "faq_answer":
        composed = _compose_faq(state, reply)
        return (composed, True) if composed else (reply.text, False)
    if kind in POLISH_KINDS:
        system = load_prompt("reply_polish", reply=reply.text)
        out = llm.llm_invoke("reply_polish", system, reply.text)
        if out and valid_polish(reply.text, out, reply.must_keep):
            return out, True
    return reply.text, False


def improve_handoff(state: AgentState, reason: str, template_summary: str) -> str:
    """LLM hand-off summary if it validates, else the deterministic template."""
    if not llm.llm_enabled():
        return template_summary
    facts = json.dumps(
        {
            "reason": reason,
            "order_id": state.get("order_id"),
            "order_status": (state.get("order") or {}).get("status"),
            "ticket_id": state.get("ticket_id"),
            "sentiment": state.get("sentiment"),
            "tools_used": sorted({*state.get("session_tools", []), *state.get("tools_called", [])}),
            "failed_attempts": state.get("failed_attempts", 0),
        }
    )
    out = llm.llm_invoke("handoff_summary", load_prompt("handoff_summary", facts_json=facts), facts)
    if out and valid_handoff(out, state.get("order_id"), state.get("ticket_id"), reason):
        return out
    return template_summary
