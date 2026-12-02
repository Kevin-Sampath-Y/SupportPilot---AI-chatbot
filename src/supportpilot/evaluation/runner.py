"""Scenario runner: loads the CSV answer key, drives the agent, checks the last response."""

import csv
import uuid
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel

from supportpilot.constants import Intent, Tool
from supportpilot.schemas import ChatRequest, ChatResponse

MESSAGE_DELIMITER = " || "


class Scenario(BaseModel):
    """One row of tests/scenarios.csv."""

    scenario_id: str
    title: str
    category: str
    messages: list[str]
    expected_intent: Intent
    expected_tool: Tool | None = None
    expected_escalated: bool
    must_include: list[str] = []
    must_not_include: list[str] = []
    setup: str | None = None
    notes: str = ""


class ScenarioResult(BaseModel):
    """Outcome of one scenario (assertions apply to the last response)."""

    scenario_id: str
    passed: bool
    checks: dict[str, bool]
    reply: str
    intent: str
    tools_called: list[str]
    escalated: bool
    latency_ms: int
    failures: list[str]


def _split(value: str) -> list[str]:
    return [part.strip() for part in value.split(";") if part.strip()]


def load_scenarios(path: str | Path) -> list[Scenario]:
    """Parse the answer-key CSV (messages split on ' || ', lists on ';')."""
    with Path(path).open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    return [
        Scenario(
            scenario_id=r["scenario_id"],
            title=r["title"],
            category=r["category"],
            messages=r["messages"].split(MESSAGE_DELIMITER),
            expected_intent=Intent(r["expected_intent"]),
            expected_tool=Tool(r["expected_tool"]) if r["expected_tool"] else None,
            expected_escalated=r["expected_escalated"].strip().lower() == "true",
            must_include=_split(r["must_include"]),
            must_not_include=_split(r["must_not_include"]),
            setup=r["setup"] or None,
            notes=r["notes"],
        )
        for r in rows
    ]


def run_scenario(s: Scenario, chat_fn: Callable[[ChatRequest], ChatResponse]) -> ScenarioResult:
    """Send all messages in one fresh session; judge the last response."""
    session_id = f"eval-{s.scenario_id}-{uuid.uuid4().hex[:8]}"
    fault = "orders_down" if s.setup == "api_down" else None
    last: ChatResponse | None = None
    for message in s.messages:
        last = chat_fn(ChatRequest(session_id=session_id, message=message, fault=fault))
    assert last is not None
    reply = last.reply.lower()
    checks = {
        "intent": last.intent == s.expected_intent,
        "tool": s.expected_tool is None or s.expected_tool in last.tools_called,
        "escalated": last.escalated == s.expected_escalated,
        "must_include": all(x.lower() in reply for x in s.must_include),
        "must_not_include": not any(x.lower() in reply for x in s.must_not_include),
    }
    failures = [f"{name} failed" for name, ok in checks.items() if not ok]
    return ScenarioResult(
        scenario_id=s.scenario_id,
        passed=all(checks.values()),
        checks=checks,
        reply=last.reply,
        intent=last.intent.value,
        tools_called=[t.value for t in last.tools_called],
        escalated=last.escalated,
        latency_ms=last.latency_ms,
        failures=failures,
    )
