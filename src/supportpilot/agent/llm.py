"""Optional Gemini layer. Every call is time-boxed, retried once, logged, and returns None on failure."""

import time
from functools import lru_cache

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from supportpilot.agent.prompts import PROMPT_VERSION
from supportpilot.config import get_settings
from supportpilot.constants import DEFAULT_SEED
from supportpilot.logging_setup import log_event


def llm_enabled() -> bool:
    """True when LLM_MODE allows Gemini and a key is available."""
    settings = get_settings()
    mode = settings.LLM_MODE.lower()
    if mode == "off":
        return False
    return bool(settings.GEMINI_API_KEY)


@lru_cache
def _build_llm(model: str, key: str, timeout: int) -> BaseChatModel:
    from langchain_google_genai import ChatGoogleGenerativeAI

    return ChatGoogleGenerativeAI(model=model, temperature=0, google_api_key=key, timeout=timeout, max_retries=0)


def get_llm() -> BaseChatModel | None:
    """The Gemini chat model, or None when LLM use is off / no key."""
    if not llm_enabled():
        return None
    settings = get_settings()
    return _build_llm(settings.GEMINI_MODEL, settings.GEMINI_API_KEY, settings.LLM_TIMEOUT_S)


def llm_invoke(task: str, system: str, user: str) -> str | None:
    """One time-boxed call (one retry after 2 s). Returns text, or None on any failure."""
    llm = get_llm()
    if llm is None:
        return None
    settings = get_settings()
    start = time.perf_counter()
    for attempt in range(2):
        try:
            text = llm.invoke([SystemMessage(content=system), HumanMessage(content=user)]).text
            ok = bool(text and text.strip())
            log_event(
                "llm_call",
                task=task,
                model=settings.GEMINI_MODEL,
                prompt_version=PROMPT_VERSION,
                temperature=0,
                seed=DEFAULT_SEED,
                ok=ok,
                latency_ms=int((time.perf_counter() - start) * 1000),
            )
            return text.strip() if ok else None
        except Exception as exc:  # noqa: BLE001 - any model/network failure falls back to deterministic output
            if attempt == 0:
                time.sleep(2)
                continue
            log_event(
                "llm_call",
                task=task,
                model=settings.GEMINI_MODEL,
                prompt_version=PROMPT_VERSION,
                ok=False,
                error=type(exc).__name__,
                latency_ms=int((time.perf_counter() - start) * 1000),
            )
    return None
