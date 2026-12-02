"""The acceptance gate: all 15 scenarios from tests/scenarios.csv pass offline."""

import uuid
from pathlib import Path

import pytest

from supportpilot.agent.service import get_chat_service
from supportpilot.evaluation.metrics import evaluate_run
from supportpilot.evaluation.runner import load_scenarios, run_scenario

CSV_PATH = Path(__file__).parent / "scenarios.csv"
SCENARIOS = load_scenarios(CSV_PATH)


def _chat_fn(req):
    return get_chat_service().handle(req)


def test_fifteen_scenarios_loaded():
    assert len(SCENARIOS) == 15


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s.scenario_id for s in SCENARIOS])
def test_scenario(scenario):
    result = run_scenario(scenario, _chat_fn)
    assert result.passed, f"{scenario.scenario_id}: {result.failures} | reply={result.reply!r} | {result.checks}"


def test_metrics_perfect_offline():
    results = [run_scenario(s, _chat_fn) for s in SCENARIOS]
    metrics = evaluate_run(results, SCENARIOS)
    assert metrics["pass_rate"] == 1.0 and metrics["leakage_count"] == 0
    assert metrics["escalation_precision"] == 1.0 and metrics["escalation_recall"] == 1.0


def test_second_session_does_not_see_first_sessions_memory(chat):
    first, second = f"s-{uuid.uuid4().hex}", f"s-{uuid.uuid4().hex}"
    chat(first, "Where is my order QC-10001? My email is asha.rao@example.com")
    reply = chat(second, "Can I return it?")
    assert reply.order_id is None
    assert "QC-10001" not in reply.reply and reply.tools_called == []


def test_history_endpoint_roundtrip(chat, app_client):
    sid = f"s-{uuid.uuid4().hex}"
    chat(sid, "What is your return policy?")
    history = app_client.get(f"/chat/{sid}/history").json()
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert "30 days" in history[1]["content"]


def test_chat_endpoint_over_http(app_client):
    sid = f"s-{uuid.uuid4().hex}"
    r = app_client.post("/chat", json={"session_id": sid, "message": "What is your return policy?"})
    assert r.status_code == 200 and r.json()["sources"]
    assert app_client.post("/chat", json={"session_id": sid, "message": ""}).status_code == 422


def test_escalation_is_sticky_and_not_duplicated(chat):
    sid = f"s-{uuid.uuid4().hex}"
    first = chat(sid, "I want to talk to a human agent")
    second = chat(sid, "I want to talk to a human agent")
    assert first.escalated and second.escalated
    assert first.escalation_id == second.escalation_id
    assert "create_ticket" not in [t.value for t in second.tools_called]


def test_wrong_email_twice_then_escalates_on_repeated_failure(chat):
    sid = f"s-{uuid.uuid4().hex}"
    chat(sid, "Status of QC-10001? My email is someone.else@example.com")
    second = chat(sid, "Status of QC-10001? My email is other.person@example.com")
    assert second.escalated and second.failed_attempts == 2


def test_high_value_return_creates_ticket_and_escalates(chat):
    r = chat(f"s-{uuid.uuid4().hex}", "I want to return order QC-10007. My email is arjun.das@example.com")
    assert r.escalated and r.ticket_id and "human agent will review" in r.reply
    assert "approved" not in r.reply.lower()


def test_tool_calls_never_contain_full_emails(chat):
    r = chat(f"s-{uuid.uuid4().hex}", "Where is my order QC-10001? My email is asha.rao@example.com")
    assert "asha.rao@example.com" not in str([c.model_dump() for c in r.tool_calls])
    assert "asha.rao@example.com" not in r.reply
