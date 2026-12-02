"""Verify a database backend end to end (use it on Neon): connect, create schema, seed, check, time.

    python scripts/verify_database.py                      # uses DATABASE_URL from .env
    python scripts/verify_database.py --url "postgresql://user:pw@host/db?sslmode=require"

Checks: driver + server version, table creation, seed, an indexed lookup latency, concurrency-safe id
counters (20 parallel ticket inserts must yield 20 distinct, gapless ids) and a full return workflow.
The password is never printed.
"""

import argparse
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))


def main() -> int:
    """Run the checks; exit code 0 only when every check passes."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", help="database URL (default: DATABASE_URL from the environment/.env)")
    parser.add_argument("--keep", action="store_true", help="do not reseed at the end (default reseeds the demo data)")
    args = parser.parse_args()
    if args.url:
        os.environ["DATABASE_URL"] = args.url

    from supportpilot.config import get_settings
    from supportpilot.db.repository import SupportRepository
    from supportpilot.db.seed import seed_database
    from supportpilot.db.session import SessionLocal, db_info, init_db
    from supportpilot.schemas import TicketCreate

    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, ok, detail))
        print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")

    t0 = time.perf_counter()
    info = db_info()
    check(
        "connect",
        True,
        f"{info['backend']} {info['version']} ({(time.perf_counter() - t0) * 1000:.0f} ms incl. cold start)",
    )
    init_db()
    check("create schema", True)
    with SessionLocal() as s:
        counts = seed_database(s, reset=True)
    check("seed synthetic data", counts["orders"] >= 40, str(counts))

    with SessionLocal() as s:
        t = time.perf_counter()
        for _ in range(20):
            SupportRepository(s).get_order_for_customer("QC-10001", "asha.rao@example.com")
        check("warm lookup latency", True, f"{(time.perf_counter() - t) * 1000 / 20:.1f} ms avg (20 lookups)")

    def make_ticket(i: int) -> str:
        with SessionLocal() as s:
            return (
                SupportRepository(s)
                .create_ticket(
                    TicketCreate(ticket_type="other", subject=f"parallel {i}", description="concurrency check")
                )
                .ticket_id
            )

    with ThreadPoolExecutor(max_workers=8) as pool:
        ids = list(pool.map(make_ticket, range(20)))
    nums = sorted(int(i.split("-")[1]) for i in ids)
    check(
        "20 parallel ticket ids are unique and gapless",
        len(set(ids)) == 20 and nums == list(range(nums[0], nums[0] + 20)),
    )

    with SessionLocal() as s:
        repo = SupportRepository(s)
        order = repo.session.get(__import__("supportpilot.db.models", fromlist=["Order"]).Order, "QC-10010")
        res = repo.create_return(order, "verification run", None)
        ok = res["ok"] and res["status"] == "pending_approval"
        decided = repo.decide_return(res["return_id"], True, "verify_database", None)
        check("high-value return waits for a human, then approves", ok and decided["status"] == "approved")

    if not args.keep:
        with SessionLocal() as s:
            seed_database(s, reset=True)
        print("(demo data restored)")
    failed = [n for n, ok, _ in results if not ok]
    print(
        f"\n{len(results) - len(failed)}/{len(results)} checks passed on {get_settings().DATABASE_URL.split('@')[-1].split('?')[0]}"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
