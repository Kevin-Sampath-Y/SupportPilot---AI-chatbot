"""Start the whole demo with one command: the API plus the two separate web apps.

  python scripts/run_demo.py            # API :8000, customer app :8501, agent app :8502
  python scripts/run_demo.py --open     # also open both apps in your browser

Works on Windows/macOS/Linux. Press Ctrl+C once to stop everything.
"""

import argparse
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "src" / "supportpilot" / "ui"


def _streamlit(script: str, port: int) -> list[str]:
    return [
        sys.executable, "-m", "streamlit", "run", str(UI / script),
        "--server.port", str(port), "--server.headless", "true", "--browser.gatherUsageStats", "false",
    ]  # fmt: skip


def _ensure_ready() -> None:
    """First run: create tables, seed synthetic data and build the knowledge index. Later runs keep your data."""
    from sqlalchemy import func, select

    from supportpilot.db.models import Customer
    from supportpilot.db.seed import ensure_demo_agents
    from supportpilot.db.session import SessionLocal, init_db

    init_db()
    with SessionLocal() as session:
        if not session.scalar(select(func.count(Customer.customer_id))):
            print("First run: seeding the demo database…")
            subprocess.run([sys.executable, "scripts/seed_db.py"], cwd=ROOT, check=True)
        ensure_demo_agents(session)
    if not (ROOT / "data" / "chroma").exists():
        print("First run: building the knowledge index…")
        subprocess.run([sys.executable, "scripts/ingest_kb.py"], cwd=ROOT, check=True)


def main() -> int:
    """Seed if needed, start the three processes, wait until they answer, then idle until Ctrl+C."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api-port", type=int, default=8000)
    ap.add_argument("--customer-port", type=int, default=8501)
    ap.add_argument("--agent-port", type=int, default=8502)
    ap.add_argument("--open", action="store_true", help="open both apps in the default browser")
    args = ap.parse_args()

    _ensure_ready()
    procs = [
        subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "supportpilot.api.main:app", "--port", str(args.api_port)], cwd=ROOT
        ),
    ]
    api = f"http://127.0.0.1:{args.api_port}"
    try:
        for _ in range(60):
            try:
                if httpx.get(f"{api}/health", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.5)
        else:
            print("The API did not start. Check the messages above.")
            return 1
        procs += [
            subprocess.Popen(_streamlit("customer_app.py", args.customer_port), cwd=ROOT),
            subprocess.Popen(_streamlit("agent_app.py", args.agent_port), cwd=ROOT),
        ]
        customer, agent = f"http://localhost:{args.customer_port}", f"http://localhost:{args.agent_port}"
        time.sleep(3)
        print(f"\n  Customer chat : {customer}\n  Agent console : {agent}\n  API docs      : {api}/docs\n")
        print(
            "  Staff logins  : priya / rahul (agents), dana (supervisor) - password in .env.example (DEMO_AGENT_PASSWORD)"
        )
        print("  Press Ctrl+C to stop everything.\n")
        if args.open:
            webbrowser.open(customer)
            webbrowser.open(agent)
        while all(p.poll() is None for p in procs):
            time.sleep(1)
        print("A process exited; shutting down.")
        return 1
    except KeyboardInterrupt:
        print("\nStopping…")
        return 0
    finally:
        for p in procs:
            p.terminate()
        for p in procs:
            try:
                p.wait(timeout=8)
            except subprocess.TimeoutExpired:
                p.kill()


if __name__ == "__main__":
    sys.exit(main())
