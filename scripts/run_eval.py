"""Run the 15 scenarios and write reports/eval_results.csv + reports/eval_report.md.

python scripts/run_eval.py --mode offline            # LLM off, in-process app (default acceptance gate)
python scripts/run_eval.py --mode live               # uses GEMINI_API_KEY from .env
python scripts/run_eval.py --base-url http://127.0.0.1:8000   # against a running uvicorn
"""

import argparse
import csv
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _prepare_env(mode: str) -> None:
    """Set LLM mode before any supportpilot module reads settings."""
    if mode == "offline":
        os.environ["LLM_MODE"] = "off"
    else:
        os.environ["LLM_MODE"] = "on"


def _ensure_data() -> None:
    """Seed the DB / ingest the KB when they are empty so the script works on a clean clone."""
    from supportpilot.db.models import Order
    from supportpilot.db.seed import seed_database
    from supportpilot.db.session import SessionLocal, init_db
    from supportpilot.rag.ingest import ingest_kb
    from supportpilot.rag.store import KBStore

    init_db()
    with SessionLocal() as session:
        if session.query(Order).count() == 0:
            seed_database(session)
    if KBStore().count() == 0:
        ingest_kb()


def _build_chat_fn(base_url: str | None):
    from supportpilot.schemas import ChatRequest, ChatResponse

    if base_url:
        import httpx

        client = httpx.Client(base_url=base_url, timeout=60.0)

        def remote(req: ChatRequest) -> ChatResponse:
            resp = client.post("/chat", json=req.model_dump())
            resp.raise_for_status()
            return ChatResponse.model_validate(resp.json())

        return remote

    from starlette.testclient import TestClient

    from supportpilot.api.main import create_app
    from supportpilot.clients.support_api import HttpSupportClient, set_support_client
    from supportpilot.config import get_settings

    _ensure_data()
    test_client = TestClient(create_app(), headers={"X-API-Key": get_settings().SUPPORT_API_KEY})
    set_support_client(HttpSupportClient(http=test_client))

    def local(req: ChatRequest) -> ChatResponse:
        resp = test_client.post("/chat", json=req.model_dump())
        resp.raise_for_status()
        return ChatResponse.model_validate(resp.json())

    return local


def _write_reports(out: Path, scenarios, results, metrics: dict, config: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with (out / "eval_results.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            ["scenario_id", "passed", "intent", "tools_called", "escalated", "latency_ms", "failures", "reply"]
        )
        for r in results:
            writer.writerow(
                [
                    r.scenario_id,
                    r.passed,
                    r.intent,
                    ";".join(r.tools_called),
                    r.escalated,
                    r.latency_ms,
                    ";".join(r.failures),
                    r.reply.replace("\n", " "),
                ]
            )
    lines = [
        "# SupportPilot evaluation report",
        "",
        f"**Result: {metrics['passed']}/{metrics['scenarios']} scenarios passed.**",
        "",
        "## Configuration",
        "",
        *[f"- {k}: `{v}`" for k, v in config.items()],
        "",
        "## Metrics",
        "",
        *[f"- {k}: {round(v, 3) if isinstance(v, float) else v}" for k, v in metrics.items()],
        "",
        "## Answer key and actual results",
        "",
        "| ID | Scenario | Input | Expected | Actual reply | Result |",
        "|---|---|---|---|---|---|",
    ]
    for s, r in zip(scenarios, results, strict=True):
        expected = (
            f"intent={s.expected_intent.value}; tool={s.expected_tool.value if s.expected_tool else '-'}; "
            f"escalated={str(s.expected_escalated).lower()}; include={'/'.join(s.must_include) or '-'}; "
            f"exclude={'/'.join(s.must_not_include) or '-'}"
        )
        cell = lambda t: t.replace("|", "\\|").replace("\n", " ")  # noqa: E731
        lines.append(
            f"| {s.scenario_id} | {cell(s.title)} | {cell(' || '.join(s.messages))} | {cell(expected)} | "
            f"{cell(r.reply)} | {'PASS' if r.passed else 'FAIL: ' + ', '.join(r.failures)} |"
        )
    (out / "eval_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    """CLI entry point; exit code 1 when any scenario fails."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mode", choices=["offline", "live"], default="offline")
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--out", default=str(ROOT / "reports"))
    args = parser.parse_args()
    _prepare_env(args.mode)

    from supportpilot.config import get_settings
    from supportpilot.evaluation.metrics import evaluate_run
    from supportpilot.evaluation.runner import load_scenarios, run_scenario

    settings = get_settings()
    if args.mode == "live" and not settings.GEMINI_API_KEY:
        print("live mode needs GEMINI_API_KEY in .env - not run")
        return 2
    scenarios = load_scenarios(ROOT / "tests" / "scenarios.csv")
    chat_fn = _build_chat_fn(args.base_url)
    results = [run_scenario(s, chat_fn) for s in scenarios]
    metrics = evaluate_run(results, scenarios)
    config = {
        "mode": args.mode,
        "LLM_MODE": settings.LLM_MODE,
        "GEMINI_MODEL": settings.GEMINI_MODEL,
        "SEED": settings.SEED,
        "EMBEDDING_BACKEND": settings.EMBEDDING_BACKEND,
        "MIN_RETRIEVAL_SCORE": settings.MIN_RETRIEVAL_SCORE,
        "prompt_version": "v1",
        "target": args.base_url or "in-process app",
    }
    _write_reports(Path(args.out), scenarios, results, metrics, config)
    for r in results:
        print(f"{r.scenario_id}: {'PASS' if r.passed else 'FAIL ' + str(r.failures)}")
    print(f"{metrics['passed']}/{metrics['scenarios']} scenarios passed")
    print({k: round(v, 3) if isinstance(v, float) else v for k, v in metrics.items()})
    return 0 if metrics["passed"] == metrics["scenarios"] else 1


if __name__ == "__main__":
    sys.exit(main())
