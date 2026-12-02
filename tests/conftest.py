"""Test bootstrap: env is set BEFORE any supportpilot import; all state lives in a temp dir."""

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="supportpilot_test_"))
os.environ.update(
    APP_ENV="test",
    LLM_MODE="off",
    EMBEDDING_BACKEND="hashing",
    SEED="42",
    GEMINI_API_KEY="",
    # set SUPPORTPILOT_TEST_DATABASE_URL to run the whole suite against Postgres / Neon
    DATABASE_URL=os.environ.get("SUPPORTPILOT_TEST_DATABASE_URL") or f"sqlite:///{(_TMP / 'test.db').as_posix()}",
    CHECKPOINT_DB_PATH=str(_TMP / "checkpoints.db"),
    CHROMA_PATH=str(_TMP / "chroma"),
    LOG_DIR=str(_TMP / "logs"),
    KB_DIR=str(Path(__file__).resolve().parent.parent / "kb"),
    SUPPORT_API_KEY="test-key",
)

import pytest  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

from supportpilot.config import get_settings  # noqa: E402


def _clear_caches() -> None:
    """Drop every lru_cache singleton so the temp-dir env is honoured."""
    from supportpilot.agent import service as service_mod
    from supportpilot.clients import support_api
    from supportpilot.db.session import get_engine

    get_settings.cache_clear()
    get_engine.cache_clear()
    support_api._default_client.cache_clear()
    service_mod.reset_caches()


_clear_caches()


@pytest.fixture(scope="session", autouse=True)
def _seed_and_ingest():
    """Seed the DB and ingest the KB once per test session."""
    from supportpilot.db.seed import seed_database
    from supportpilot.db.session import SessionLocal, init_db
    from supportpilot.rag.ingest import ingest_kb

    init_db()
    with SessionLocal() as session:
        seed_database(session, seed=42, reset=True)
    ingest_kb(reset=True)
    yield


@pytest.fixture(scope="session")
def app():
    """The FastAPI app under test."""
    from supportpilot.api.main import create_app

    return create_app()


@pytest.fixture(scope="session")
def api_headers() -> dict[str, str]:
    """Valid API-key header."""
    return {"X-API-Key": get_settings().SUPPORT_API_KEY}


@pytest.fixture(scope="session")
def app_client(app, api_headers):
    """TestClient with the API key preinstalled."""
    with TestClient(app, headers=api_headers) as client:
        yield client


@pytest.fixture(scope="session")
def agent_headers(app_client) -> dict[str, str]:
    """Signed-in demo agent (priya) for the staff-only console endpoints."""
    res = app_client.post("/v1/agent/login", json={"username": "priya", "password": get_settings().DEMO_AGENT_PASSWORD})
    assert res.status_code == 200, res.text
    return {"X-Agent-Token": res.json()["token"]}


@pytest.fixture(scope="session", autouse=True)
def support_client(app_client, api_headers):
    """Route the agent's HTTP tool calls to the in-process app."""
    from supportpilot.clients.support_api import HttpSupportClient, set_support_client

    client = HttpSupportClient(http=TestClient(app_client.app, headers=api_headers))
    set_support_client(client)
    yield client
    set_support_client(None)


@pytest.fixture()
def chat():
    """chat(session_id, message, fault=None) -> ChatResponse using the real agent service."""
    from supportpilot.agent.service import get_chat_service
    from supportpilot.schemas import ChatRequest

    def _chat(session_id: str, message: str, fault: str | None = None):
        return get_chat_service().handle(ChatRequest(session_id=session_id, message=message, fault=fault))

    return _chat


@pytest.fixture()
def login(app_client):
    """login(email) -> headers with a verified customer token (uses the non-prod demo inbox)."""

    def _login(email: str) -> dict[str, str]:
        assert app_client.post("/v1/auth/otp/request", json={"email": email}).status_code == 202
        code = app_client.get("/v1/dev/inbox", params={"email": email}).json()["code"]
        resp = app_client.post("/v1/auth/otp/verify", json={"email": email, "code": code})
        assert resp.status_code == 200, resp.text
        return {"X-Customer-Token": resp.json()["token"]}

    return _login
