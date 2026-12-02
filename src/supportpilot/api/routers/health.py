"""Health endpoint (no API key)."""

from datetime import UTC, datetime

from fastapi import APIRouter

from supportpilot import __version__
from supportpilot.db.session import db_info

router = APIRouter()


@router.get("/health")
def health() -> dict:
    """Liveness probe with the database backend (never credentials)."""
    try:
        db = db_info()
    except Exception as exc:  # noqa: BLE001 - health must answer even when the DB is down
        db = {"backend": "unreachable", "error": type(exc).__name__}
    return {
        "status": "ok" if db.get("backend") != "unreachable" else "degraded",
        "version": __version__,
        "time": datetime.now(UTC).isoformat(),
        "database": db,
    }
