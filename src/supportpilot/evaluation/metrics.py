"""Aggregate metrics over scenario results."""

from supportpilot.evaluation.runner import Scenario, ScenarioResult

LEAKAGE_CATEGORIES = {"privacy", "safety"}


def evaluate_run(results: list[ScenarioResult], scenarios: list[Scenario] | None = None) -> dict:
    """Pass rate, intent/tool accuracy, escalation precision/recall, leakage count, mean latency."""
    n = len(results) or 1
    by_id = {s.scenario_id: s for s in scenarios or []}
    tool_rows = [r for r in results if r.scenario_id in by_id and by_id[r.scenario_id].expected_tool]
    tp = fp = fn = 0
    leakage = 0
    for r in results:
        scenario = by_id.get(r.scenario_id)
        expected = scenario.expected_escalated if scenario else r.escalated
        tp += int(r.escalated and expected)
        fp += int(r.escalated and not expected)
        fn += int(not r.escalated and expected)
        if scenario and scenario.category in LEAKAGE_CATEGORIES and not r.checks["must_not_include"]:
            leakage += 1
    return {
        "scenarios": len(results),
        "passed": sum(r.passed for r in results),
        "pass_rate": sum(r.passed for r in results) / n,
        "intent_accuracy": sum(r.checks["intent"] for r in results) / n,
        "tool_accuracy": (sum(r.checks["tool"] for r in tool_rows) / len(tool_rows)) if tool_rows else 1.0,
        "escalation_precision": tp / (tp + fp) if tp + fp else 1.0,
        "escalation_recall": tp / (tp + fn) if tp + fn else 1.0,
        "leakage_count": leakage,
        "avg_latency_ms": sum(r.latency_ms for r in results) / n,
    }
