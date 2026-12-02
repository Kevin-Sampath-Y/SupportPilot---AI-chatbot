"""Shared UI plumbing: API client (HTTP, or in-process for tests), session defaults, sidebar badges."""

import json
import os
from collections.abc import Iterator
from typing import Any

import httpx
import streamlit as st

from supportpilot.config import get_settings


class BackendError(Exception):
    """The backend could not be reached."""


class Api:
    """Thin wrapper over the FastAPI backend. `http` is an httpx.Client or a Starlette TestClient."""

    def __init__(self, http: Any) -> None:
        self.http = http

    def call(
        self, method: str, path: str, token: str | None = None, agent_token: str | None = None, **kw: Any
    ) -> tuple[int, Any]:
        """(status, json). `token` is a customer token, `agent_token` a staff token. Raises BackendError when unreachable."""
        headers = {}
        if token:
            headers["X-Customer-Token"] = token
        if agent_token:
            headers["X-Agent-Token"] = agent_token
        try:
            resp = self.http.request(method, path, headers=headers, **kw)
        except httpx.HTTPError as exc:
            raise BackendError(str(exc)) from exc
        try:
            return resp.status_code, resp.json()
        except ValueError:
            return resp.status_code, None

    def stream_chat(self, payload: dict) -> Iterator[dict]:
        """Yield SSE events from POST /chat/stream."""
        try:
            with self.http.stream("POST", "/chat/stream", json=payload, timeout=120.0) as resp:
                if resp.status_code != 200:
                    raise BackendError(f"chat returned HTTP {resp.status_code}")
                for line in resp.iter_lines():
                    if line.startswith("data: "):
                        yield json.loads(line[6:])
        except httpx.HTTPError as exc:
            raise BackendError(str(exc)) from exc


@st.cache_resource
def get_api() -> Api:
    """HTTP client to SUPPORT_API_BASE_URL, or an in-process app when UI_INPROCESS=1 (tests, single-process demos)."""
    settings = get_settings()
    headers = {"X-API-Key": settings.SUPPORT_API_KEY}
    if os.environ.get("UI_INPROCESS") == "1":
        from starlette.testclient import TestClient

        from supportpilot.api.main import create_app
        from supportpilot.clients.support_api import HttpSupportClient, set_support_client

        app = create_app()
        set_support_client(HttpSupportClient(http=TestClient(app, headers=headers)))
        client = TestClient(app, headers=headers)
        client.__enter__()  # run the startup lifespan (creates tables)
        return Api(client)
    return Api(httpx.Client(base_url=settings.SUPPORT_API_BASE_URL, headers=headers, timeout=60.0))


def agent_call(method: str, path: str, **kw: Any) -> tuple[int, Any]:
    """Call a staff endpoint with the signed-in agent's token. An expired/invalid token signs the agent out."""
    ss = st.session_state
    status, body = get_api().call(method, path, agent_token=ss.get("agent_token"), **kw)
    if status == 401 and isinstance(body, dict) and body.get("code") == "AGENT_LOGIN_REQUIRED":
        ss.agent = ss.agent_token = None
        ss.agent_notice = "Your session expired. Please sign in again."
        st.rerun()
    return status, body


def api_down_banner(exc: Exception) -> None:
    """Friendly error when the backend is unreachable."""
    st.error(
        f"Can't reach the SupportPilot API at {get_settings().SUPPORT_API_BASE_URL}. Is `uvicorn` running? ({exc})"
    )


def health() -> dict | None:
    """Backend health (None when unreachable)."""
    try:
        status, body = get_api().call("GET", "/health")
        return body if status == 200 else None
    except BackendError:
        return None


def status_chips(h: dict | None) -> str:
    """Engine + database + memory badges for the sidebar."""
    from supportpilot.brain.llm import gemini_models, mode
    from supportpilot.ui.theme import chip

    m = mode()
    engine = {
        "gemini": chip(f"Gemini · {gemini_models()[0]}", "ok"),
        "demo": chip("Offline demo brain (no API key)", "warn"),
        "rules": chip("Rules engine (v1)", "warn"),
    }[m]
    if h is None:
        db = chip("API offline", "bad")
    else:
        backend = h["database"]["backend"]
        url = get_settings().DATABASE_URL
        label = "Neon Postgres" if "neon.tech" in url else ("PostgreSQL" if backend == "postgresql" else "SQLite")
        db = chip(f"DB · {label}", "ok" if backend == "postgresql" else "info")
    return f"{engine}<br>{db}{chip('Memory on', 'vio')}{chip('Fact-check on', 'vio')}"
