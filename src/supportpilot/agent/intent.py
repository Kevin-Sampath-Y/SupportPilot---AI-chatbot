"""Rule-based intent classification (priority order from the spec) with an optional validated LLM fallback."""

import json
import re
from dataclasses import dataclass, field

from supportpilot.agent.guardrails import contains_injection
from supportpilot.agent.nlu import extract_entities, is_dissatisfied_with_answer, refers_to_existing_order
from supportpilot.agent.sentiment import analyze_sentiment
from supportpilot.agent.state import AgentState
from supportpilot.constants import Intent, Sentiment


@dataclass
class IntentResult:
    """Classifier output. `source` is rule | llm | fallback."""

    intent: Intent
    confidence: float
    flags: list[str] = field(default_factory=list)
    source: str = "rule"


def _rx(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


_HUMAN_WORD = _rx(r"\b(human|person|live agent|agent|representative|manager|supervisor|someone)\b")
_HUMAN_VERB = _rx(r"(talk|speak|chat|connect|transfer|escalate|get|need|want|let me)")
_HUMAN_PHRASE = _rx(r"human agent|real person|talk to a person")
_COMPLAINT = _rx(
    r"complain|complaint|unacceptable|terrible service|worst service|scam|compensation|damaged|wrong item|never arrived"
)
_FAQ_GENERIC = _rx(
    r"policy|policies|window|how many days|how long|how much|methods|accept|international|business days|which items"
)
_FAQ_STARTS = _rx(
    r"^\s*(what is your|what are your|do you|does)\b.*"
    r"\b(return|refund|shipping|delivery|payment|exchange|warranty|support hours)"
)
_RETURN = _rx(r"return|refund|exchange|send back|money back|replace")
_ORDER_KW = _rx(
    r"where is|track|tracking|status|my order|order number|has it shipped|when will|delivery date|parcel|package"
)
_FAQ_KW = _rx(r"shipping|delivery|payment|cancel|damaged|address|contact|hours|privacy|stock|international|warranty")
_OUT_OF_SCOPE = _rx(
    r"\b(poem|joke|story|song|weather|recipe|code|python|capital of|translate|stock price|movie|football|write me|"
    r"tell me about yourself)\b"
)
_QUESTION_START = _rx(r"^\s*(do you|does|can you|can i|is there|are there|what|how|when|where|which|why)\b")
_SMALLTALK = _rx(
    r"^\s*(hi|hello|hey|thanks|thank you|thanks a lot|good (morning|afternoon|evening)|ok|okay|bye)[\s!.]*$"
)


def _tokens(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9']+", text)


def _has_keyword_intent(text: str) -> bool:
    """True when rules 5-9b would fire on keywords alone (order-id clauses ignored)."""
    if _FAQ_GENERIC.search(text) or _FAQ_STARTS.search(text):
        return True
    if _RETURN.search(text) or _ORDER_KW.search(text) or _FAQ_KW.search(text) or _OUT_OF_SCOPE.search(text):
        return True
    return len(_tokens(text)) >= 3 and (text.strip().endswith("?") or bool(_QUESTION_START.search(text)))


def _llm_classify(message: str, state: AgentState) -> IntentResult | None:
    """Rule 12: JSON classifier via Gemini; accepted only when valid and confident (>= 0.6)."""
    from supportpilot.agent.llm import llm_enabled, llm_invoke
    from supportpilot.agent.prompts import load_prompt

    if not llm_enabled():
        return None
    system = load_prompt(
        "intent_classifier",
        pending_intent=str(state.get("pending_intent")),
        last_intent=str(state.get("last_intent")),
        message=message,
    )
    raw = llm_invoke("intent", system, message)
    if raw is None:
        return None
    try:
        data = json.loads(re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip())
        intent = Intent(data["intent"])
        confidence = float(data["confidence"])
    except (ValueError, KeyError, TypeError):
        return None
    if confidence < 0.6:
        return None
    return IntentResult(intent, confidence, [], "llm")


def classify_intent(message: str, state: AgentState) -> IntentResult:
    """Classify a message. Rules run in the spec's priority order; the first match wins."""
    text = message.strip()
    entities = extract_entities(text)
    sentiment, _ = analyze_sentiment(text)

    if contains_injection(text):  # 1
        return IntentResult(Intent.out_of_scope, 0.99, ["injection"])
    if _HUMAN_PHRASE.search(text) or (_HUMAN_WORD.search(text) and _HUMAN_VERB.search(text)):  # 2
        return IntentResult(Intent.human_request, 0.99)
    if sentiment == Sentiment.angry or _COMPLAINT.search(text):  # 3
        return IntentResult(Intent.complaint, 0.95)
    if is_dissatisfied_with_answer(text) and state.get("last_intent"):  # 4
        return IntentResult(Intent(state["last_intent"]), 0.9, ["repeat_failure"])

    has_keyword = _has_keyword_intent(text)
    if state.get("pending_intent") and entities and not has_keyword:  # 10 (checked early: see spec 9.4)
        return IntentResult(Intent(state["pending_intent"]), 0.9, ["followup"])

    if (  # 5
        "order_id" not in entities
        and not refers_to_existing_order(text)
        and (_FAQ_GENERIC.search(text) or _FAQ_STARTS.search(text))
    ):
        return IntentResult(Intent.faq_policy, 0.9)
    if _RETURN.search(text):  # 6
        return IntentResult(Intent.return_refund, 0.9)
    if _ORDER_KW.search(text) or "order_id" in entities:  # 7
        return IntentResult(Intent.order_status, 0.9)
    if _FAQ_KW.search(text):  # 8
        return IntentResult(Intent.faq_policy, 0.8)
    if _OUT_OF_SCOPE.search(text):  # 9
        return IntentResult(Intent.out_of_scope, 0.9)
    if len(_tokens(text)) >= 3 and (text.endswith("?") or _QUESTION_START.search(text)):  # 9b
        return IntentResult(Intent.faq_policy, 0.7)
    if _SMALLTALK.match(text):  # greetings / thanks
        return IntentResult(Intent.unclear, 0.9, ["smalltalk"])
    if len(_tokens(text)) <= 4 and not entities:  # 11
        return IntentResult(Intent.unclear, 0.9)
    llm_result = _llm_classify(text, state)  # 12
    if llm_result is not None:
        return llm_result
    return IntentResult(Intent.unclear, 0.3, [], "fallback")  # 13
