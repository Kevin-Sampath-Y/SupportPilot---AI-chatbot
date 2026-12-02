"""One command to verify everything: seed -> ingest -> calibrate -> lint -> pytest -> 15 spec scenarios -> 15 complex scenarios.

  python scripts/run_all.py
Works on Windows/macOS/Linux without `make`.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STEPS = [
    ("Seed database", [sys.executable, "scripts/seed_db.py"]),
    ("Ingest knowledge base", [sys.executable, "scripts/ingest_kb.py"]),
    ("Retrieval calibration", [sys.executable, "scripts/calibrate_retrieval.py"]),
    ("Lint (ruff)", [sys.executable, "-m", "ruff", "check", "."]),
    ("Unit + scenario tests (pytest)", [sys.executable, "-m", "pytest", "-q"]),
    (
        "Evaluate 15 spec scenarios (rules engine, offline)",
        [sys.executable, "scripts/run_eval.py", "--mode", "offline"],
    ),
    (
        "Evaluate 15 complex scenarios (v2 agent, offline demo brain)",
        [sys.executable, "scripts/run_eval_v2.py", "--mode", "demo"],
    ),
]


def main() -> int:
    """Run each step; stop at the first failure."""
    for title, cmd in STEPS:
        print(f"\n=== {title} ===", flush=True)
        if subprocess.run(cmd, cwd=ROOT).returncode != 0:
            print(f"\nFAILED at step: {title}")
            return 1
    print("\nALL STEPS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
