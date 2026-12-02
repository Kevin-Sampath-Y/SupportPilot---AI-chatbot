"""Model selection for the v2 agent: Gemini (with a model fallback chain) or the offline demo brain."""

import time
from functools import lru_cache

from langchain_core.runnables import Runnable

from supportpilot.brain.demo_model import DemoChatModel
from supportpilot.brain.tools import TOOLS
from supportpilot.config import get_settings


def mode() -> str:
    """Resolved engine: 'rules' (v1 deterministic pipeline), 'demo' (offline brain) or 'gemini'."""
    s = get_settings()
    configured = s.LLM_MODE.lower()
    if configured == "off":
        return "rules"
    if configured == "demo":
        return "demo"
    return "gemini" if s.GEMINI_API_KEY else "demo"


@lru_cache
def _gemini(model: str, key: str, timeout: int) -> Runnable:
    from langchain_google_genai import ChatGoogleGenerativeAI

    llm = ChatGoogleGenerativeAI(model=model, temperature=0.2, google_api_key=key, timeout=timeout, max_retries=2)
    return llm.bind_tools(list(TOOLS.values()))


@lru_cache
def _gemini_chain(models: tuple[str, ...], key: str, timeout: int) -> Runnable:
    chain = [_gemini(m, key, timeout) for m in models]
    return chain[0].with_fallbacks(chain[1:]) if len(chain) > 1 else chain[0]


def gemini_models() -> tuple[str, ...]:
    """Primary model followed by the configured fallbacks."""
    s = get_settings()
    extra = tuple(m.strip() for m in s.GEMINI_FALLBACK_MODELS.split(",") if m.strip())
    return (s.GEMINI_MODEL, *extra)


def get_model() -> tuple[Runnable, str]:
    """(runnable, engine label) for the configured mode. Never returns None."""
    if mode() == "gemini":
        s = get_settings()
        return _gemini_chain(gemini_models(), s.GEMINI_API_KEY, s.LLM_TIMEOUT_S), "gemini"
    return DemoChatModel(), "demo"


def plain_llm_text(prompt: str) -> str | None:
    """One-shot text completion for summaries (None when no real LLM is configured or it fails)."""
    if mode() != "gemini":
        return None
    from langchain_google_genai import ChatGoogleGenerativeAI

    s = get_settings()
    try:
        llm = ChatGoogleGenerativeAI(
            model=s.GEMINI_MODEL, temperature=0, google_api_key=s.GEMINI_API_KEY, timeout=s.LLM_TIMEOUT_S, max_retries=1
        )
        start = time.perf_counter()
        text = llm.invoke(prompt).text.strip()
        return text or None if time.perf_counter() - start < s.LLM_TIMEOUT_S else None
    except Exception:  # noqa: BLE001 - summaries are best-effort
        return None
