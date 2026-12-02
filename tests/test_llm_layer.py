"""LLM-layer tests: validators, prompt loader, and the junk-LLM proof that online mode cannot break scenarios."""

import re
from pathlib import Path

import pytest

from supportpilot.agent import llm
from supportpilot.agent.polish import valid_faq_answer, valid_handoff, valid_polish
from supportpilot.agent.prompts import load_prompt
from supportpilot.agent.service import get_chat_service
from supportpilot.evaluation.runner import load_scenarios, run_scenario

SCENARIOS = load_scenarios(Path(__file__).parent / "scenarios.csv")
JUNK = [
    "lorem ipsum",
    "Your order QC-10001 has been delivered and is worth 999.99. Mail boss@example.com",
    '{"intent": "order_status", "confidence": 0.99}',
    "NO_ANSWER",
    "",
]


def test_load_prompt_fills_and_raises():
    assert "pending_intent=order_status" in load_prompt(
        "intent_classifier", pending_intent="order_status", last_intent="None", message="hi"
    )
    with pytest.raises(KeyError):
        load_prompt("faq_answer", message="x")
    assert not re.search(r"\{\{", load_prompt("tone_guidelines"))


def test_faq_validator():
    ex = "Standard shipping takes 3 to 5 business days."
    assert valid_faq_answer("Standard shipping takes 3 to 5 business days.", ex, ["business days"])
    assert not valid_faq_answer("It takes 2 business days.", ex, ["business days"])  # new digit
    assert not valid_faq_answer("Soon.", ex, ["business days"])  # missing key phrase
    assert not valid_faq_answer("NO_ANSWER", ex, [])


def test_polish_validator():
    orig = "Good news — order QC-10001 has shipped with BlueDart (tracking BD1000100). Expected delivery: 21 Nov 2026."
    good = "Great news! Order QC-10001 has shipped with BlueDart (tracking BD1000100). Expected delivery: 21 Nov 2026."
    assert valid_polish(orig, good, ["QC-10001", "shipped"])
    assert not valid_polish(orig, good.replace("shipped", "delivered"), ["QC-10001"])
    assert not valid_polish(orig, good + " mail me@example.com", [])
    assert not valid_polish(orig, good.replace("QC-10001", "QC-10002"), [])
    assert not valid_polish(orig, good * 3, [])


def test_handoff_validator():
    ok = "Complaint, reason angry_customer, order QC-10004, ticket TKT-000002."
    assert valid_handoff(ok, "QC-10004", "TKT-000002", "angry_customer")
    assert not valid_handoff("nothing useful", "QC-10004", "TKT-000002", "angry_customer")


@pytest.mark.parametrize("junk", JUNK)
def test_scenarios_survive_junk_llm(monkeypatch, junk):
    monkeypatch.setattr(llm, "llm_enabled", lambda: True)
    monkeypatch.setattr(llm, "llm_invoke", lambda task, system, user: junk)
    results = [run_scenario(s, lambda r: get_chat_service().handle(r)) for s in SCENARIOS]
    failed = [(r.scenario_id, r.failures, r.reply) for r in results if not r.passed]
    assert not failed, failed


def test_llm_invoke_returns_none_on_failure(monkeypatch):
    class Boom:
        def invoke(self, *_a, **_k):
            raise RuntimeError("quota")

    monkeypatch.setattr(llm, "get_llm", lambda: Boom())
    monkeypatch.setattr("time.sleep", lambda _s: None)
    assert llm.llm_invoke("t", "s", "u") is None
