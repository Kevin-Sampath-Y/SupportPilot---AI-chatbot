"""HTTP client the agent tools use to reach the /v1 support API (never the repository directly)."""

import time
from functools import lru_cache
from typing import Any, Literal, Protocol

import httpx
from pydantic import BaseModel

from supportpilot.config import get_settings
from supportpilot.schemas import EscalationCreate, EscalationOut, OrderOut, TicketCreate, TicketOut


class OrderResult(BaseModel):
    """Outcome of an order lookup; never raises for expected failures."""

    ok: bool
    order: OrderOut | None = None
    error: Literal["not_found", "unavailable", "unauthorized", "unknown"] | None = None


class SupportClient(Protocol):
    """Interface used by the agent tools."""

    def get_order(self, order_id: str, email: str, fault: str | None = None) -> OrderResult: ...
    def create_ticket(self, data: TicketCreate) -> TicketOut: ...
    def create_escalation(self, data: EscalationCreate) -> EscalationOut: ...
    def call(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        params: dict | None = None,
        json: Any = None,
        fault: str | None = None,
    ) -> tuple[int, Any]: ...


class HttpSupportClient:
    """httpx-based client. `http` can be any object with .get/.post (e.g. Starlette TestClient)."""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        transport: httpx.BaseTransport | None = None,
        http: Any = None,
    ) -> None:
        settings = get_settings()
        self.api_key = api_key or settings.SUPPORT_API_KEY
        self._headers = {"X-API-Key": self.api_key}
        self.http = http or httpx.Client(
            base_url=base_url or settings.SUPPORT_API_BASE_URL,
            headers=self._headers,
            timeout=5.0,
            transport=transport,
        )

    def get_order(self, order_id: str, email: str, fault: str | None = None) -> OrderResult:
        """Look up an order; retries once on 5xx / timeout / connection errors."""
        headers = dict(self._headers)
        if fault == "orders_down":
            headers["X-Fault"] = "orders_down"
        for attempt in range(2):
            try:
                resp = self.http.get(f"/v1/orders/{order_id}", params={"email": email}, headers=headers)
            except (httpx.TimeoutException, httpx.TransportError):
                resp = None
            if resp is not None and resp.status_code < 500:
                break
            if attempt == 0:
                time.sleep(0.2)
        else:
            return OrderResult(ok=False, error="unavailable")
        if resp.status_code == 200:
            return OrderResult(ok=True, order=OrderOut.model_validate(resp.json()))
        if resp.status_code in (404, 422):
            return OrderResult(ok=False, error="not_found")
        if resp.status_code == 401:
            return OrderResult(ok=False, error="unauthorized")
        return OrderResult(ok=False, error="unknown")

    def call(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        params: dict | None = None,
        json: Any = None,
        fault: str | None = None,
    ) -> tuple[int, Any]:
        """Generic /v1 call used by the v2 agent tools. Returns (status, body); status 0 = service unavailable.

        Retries once on 5xx / timeout. The customer token (if any) is sent as X-Customer-Token.
        """
        headers = dict(self._headers)
        if token:
            headers["X-Customer-Token"] = token
        if fault == "orders_down":
            headers["X-Fault"] = "orders_down"
        resp = None
        for attempt in range(2):
            try:
                resp = self.http.request(method, path, params=params, json=json, headers=headers)
            except (httpx.TimeoutException, httpx.TransportError):
                resp = None
            if resp is not None and resp.status_code < 500:
                break
            if attempt == 0:
                time.sleep(0.2)
        else:
            return 0, {"code": "SERVICE_UNAVAILABLE"}
        try:
            return resp.status_code, resp.json()
        except ValueError:
            return resp.status_code, {}

    def create_ticket(self, data: TicketCreate) -> TicketOut:
        """Create a ticket (raises on failure; the tool layer handles that)."""
        resp = self.http.post("/v1/tickets", json=data.model_dump(mode="json"), headers=self._headers)
        resp.raise_for_status()
        return TicketOut.model_validate(resp.json())

    def create_escalation(self, data: EscalationCreate) -> EscalationOut:
        """Create an escalation (raises on failure; the tool layer handles that)."""
        resp = self.http.post("/v1/escalations", json=data.model_dump(mode="json"), headers=self._headers)
        resp.raise_for_status()
        return EscalationOut.model_validate(resp.json())


_override: SupportClient | None = None


def set_support_client(client: SupportClient | None) -> None:
    """Install (or clear) a client override, used by tests."""
    global _override
    _override = client


@lru_cache
def _default_client() -> HttpSupportClient:
    return HttpSupportClient()


def get_support_client() -> SupportClient:
    """Return the override if set, else the cached HTTP client."""
    return _override or _default_client()
