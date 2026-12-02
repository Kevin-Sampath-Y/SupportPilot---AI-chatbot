"""Conversation memory: recent turns verbatim, older turns folded into a rolling summary."""

import re

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, RemoveMessage

from supportpilot.agent.guardrails import redact_emails
from supportpilot.brain.llm import plain_llm_text
from supportpilot.config import get_settings


def heuristic_summary(previous: str, old: list[BaseMessage]) -> str:
    """Offline summary: one clipped line per customer request, plus the previous summary."""
    lines = [previous] if previous else []
    for m in old:
        if isinstance(m, HumanMessage):
            lines.append("Customer: " + redact_emails(re.sub(r"\s+", " ", str(m.content)), set())[:110])
        elif isinstance(m, AIMessage) and m.content:
            lines.append("Pip: " + re.sub(r"[*_]", "", str(m.content)).split("\n")[0][:90])
    return "\n".join(lines)[-1100:]


def fold_old_turns(messages: list[BaseMessage], summary: str) -> tuple[list[RemoveMessage], str]:
    """When the transcript outgrows 2x LLM_HISTORY_MESSAGES, summarise the oldest turns and remove them."""
    keep = get_settings().LLM_HISTORY_MESSAGES
    if len(messages) <= keep * 2:
        return [], summary
    old = messages[:-keep]
    transcript = "\n".join(
        f"{'Customer' if isinstance(m, HumanMessage) else 'Pip'}: {str(m.content)[:300]}" for m in old
    )
    prompt = (
        "Summarise this support conversation for the agent's memory in under 120 words. Keep order ids, decisions, "
        "tickets, pending issues and the customer's goals. No emails.\n"
        f"Previous summary: {summary or 'none'}\n{transcript}"
    )
    new = plain_llm_text(prompt) or heuristic_summary(summary, old)
    return [RemoveMessage(id=m.id) for m in old if m.id], new
