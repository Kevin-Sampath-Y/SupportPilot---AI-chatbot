"""Support API tests: auth, order privacy, tickets, escalations, fault injection."""

import pytest


def test_health_no_key_needed(app):
    from starlette.testclient import TestClient

    r = TestClient(app).get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_missing_key_is_401(app):
    from starlette.testclient import TestClient

    r = TestClient(app).get("/v1/orders/QC-10001", params={"email": "asha.rao@example.com"})
    assert r.status_code == 401 and r.json()["code"] == "UNAUTHORIZED"


def test_order_ok(app_client):
    r = app_client.get("/v1/orders/QC-10001", params={"email": "asha.rao@example.com"})
    assert r.status_code == 200
    assert r.json()["status"] == "shipped"


def test_order_id_without_hyphen_and_email_case(app_client):
    r = app_client.get("/v1/orders/qc10001", params={"email": " ASHA.RAO@example.com "})
    assert r.status_code == 200


def test_wrong_email_and_unknown_id_have_identical_bodies(app_client):
    wrong_email = app_client.get("/v1/orders/QC-10001", params={"email": "someone.else@example.com"})
    unknown = app_client.get("/v1/orders/QC-99999", params={"email": "asha.rao@example.com"})
    assert wrong_email.status_code == unknown.status_code == 404
    assert wrong_email.json() == unknown.json()


def test_bad_order_id_is_422(app_client):
    r = app_client.get("/v1/orders/BAD", params={"email": "a@example.com"})
    assert r.status_code == 422 and r.json()["code"] == "INVALID_ORDER_ID"


def test_days_since_delivery(app_client):
    old = app_client.get("/v1/orders/QC-10003", params={"email": "ravi.kumar@example.com"}).json()
    new = app_client.get("/v1/orders/QC-10002", params={"email": "asha.rao@example.com"}).json()
    assert old["days_since_delivery"] == 45
    assert new["days_since_delivery"] == 12


def test_ticket_create_and_fetch(app_client):
    payload = {
        "customer_email": "asha.rao@example.com",
        "order_id": "QC-10002",
        "ticket_type": "return_request",
        "subject": "Return",
        "description": "Customer wants to return",
    }
    r = app_client.post("/v1/tickets", json=payload)
    assert r.status_code == 201
    body = r.json()
    assert body["ticket_id"].startswith("TKT-") and len(body["ticket_id"]) == 10
    assert body["status"] == "open" and body["priority"] == "normal"
    got = app_client.get(f"/v1/tickets/{body['ticket_id']}")
    assert got.status_code == 200 and got.json()["order_id"] == "QC-10002"
    assert app_client.get("/v1/tickets/TKT-999999").json()["code"] == "TICKET_NOT_FOUND"


def test_ticket_validation_error(app_client):
    r = app_client.post("/v1/tickets", json={"subject": "x"})
    assert r.status_code == 422


def test_escalation_create_and_list(app_client):
    r = app_client.post(
        "/v1/escalations",
        json={"session_id": "s1", "reason": "human_requested", "summary": "needs human"},
    )
    assert r.status_code == 201
    assert r.json()["escalation_id"].startswith("ESC-")
    listing = app_client.get("/v1/escalations", params={"limit": 5})
    assert listing.status_code == 200 and len(listing.json()) >= 1


def test_escalation_unknown_ticket_404(app_client):
    r = app_client.post(
        "/v1/escalations",
        json={"session_id": "s1", "reason": "complaint", "summary": "x", "ticket_id": "TKT-987654"},
    )
    assert r.status_code == 404 and r.json()["code"] == "TICKET_NOT_FOUND"


@pytest.mark.parametrize("path", ["/v1/orders/QC-10001?email=asha.rao@example.com"])
def test_fault_injection_only_hits_orders(app_client, path):
    down = app_client.get(path, headers={"X-Fault": "orders_down"})
    assert down.status_code == 503 and down.json()["code"] == "SERVICE_UNAVAILABLE"
    ok = app_client.get("/v1/escalations", headers={"X-Fault": "orders_down"})
    assert ok.status_code == 200
