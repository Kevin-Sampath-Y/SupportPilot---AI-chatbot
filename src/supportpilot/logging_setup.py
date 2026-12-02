"""Stdlib logging plus a JSONL event log used for turn, tool and model-call records."""

import json
import logging
from datetime import UTC, datetime
from pathlib import Path

from supportpilot.config import get_settings


def configure_logging() -> None:
    """Configure plain INFO logging once."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def log_event(name: str, **fields: object) -> None:
    """Append one JSON line to LOG_DIR/events.jsonl. Never raises; callers pass masked data only."""
    try:
        log_dir = Path(get_settings().LOG_DIR)
        log_dir.mkdir(parents=True, exist_ok=True)
        record = {"event": name, "ts": datetime.now(UTC).isoformat(timespec="seconds"), **fields}
        with (log_dir / "events.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, default=str) + "\n")
    except OSError:
        logging.getLogger(__name__).warning("could not write event log")
