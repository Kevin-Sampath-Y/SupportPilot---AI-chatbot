"""v2 API: OTP login, order history, self-service actions, human-approved returns, console."""

import pytest


@pytest.fixture(scope="module", autouse=True)
def _reseed_after_module():
    """These tests mutate seed orders; restore the pristine dataset for any test that runs later."""
    yield
    from supportpilot.db.seed import seed_database
    from supportpilot.db.session import SessionLocal

    with SessionLocal() as session:
        seed_database(session, seed=42, reset=True)


def test_otp_request_does_not_enumerate_accounts(app_client):
    known = app_client.post("/v1/auth/otp/request", json={"email": "asha.rao@example.com"})
    unknown = app_client.post("/v1/auth/otp/request", json={"email": "nobody@example.com"})
    assert known.status_code == unknown.status_code == 202 and known.json() == unknown.json()
    assert app_client.get("/v1/dev/inbox", params={"email": "nobody@example.com"}).json()["code"] is None


def test_otp_wrong_code_expires_after_attempts(app_client):
    email = "ravi.kumar@example.com"
    app_client.post("/v1/auth/otp/request", json={"email": email})
    good = app_client.get("/v1/dev/inbox", params={"email": email}).json()["code"]
    bad = "000000" if good != "000000" else "111111"
    for _ in range(5):
        assert app_client.post("/v1/auth/otp/verify", json={"email": email, "code": bad}).status_code == 401
    # attempt limit reached: even the right code is now refused
    assert app_client.post("/v1/auth/otp/verify", json={"email": email, "code": good}).status_code == 401


def test_code_is_single_use(app_client):
    email = "meera.iyer@example.com"
    app_client.post("/v1/auth/otp/request", json={"email": email})
    code = app_client.get("/v1/dev/inbox", params={"email": email}).json()["code"]
    assert app_client.post("/v1/auth/otp/verify", json={"email": email, "code": code}).status_code == 200
    assert app_client.post("/v1/auth/otp/verify", json={"email": email, "code": code}).status_code == 401


def test_me_orders_requires_token_and_rejects_forgery(app_client):
    assert app_client.get("/v1/me/orders").status_code == 401
    assert app_client.get("/v1/me/orders", headers={"X-Customer-Token": "abc.def"}).status_code == 401


def test_order_history_is_only_the_customers_own(app_client, login):
    h = login("asha.rao@example.com")
    orders = app_client.get("/v1/me/orders", headers=h).json()
    ids = {o["order_id"] for o in orders}
    assert {"QC-10001", "QC-10002", "QC-10009", "QC-10010"} <= ids
    assert "QC-10003" not in ids
    assert app_client.get("/v1/me/orders/QC-10003", headers=h).status_code == 404  # someone else's order


def test_cancel_only_unshipped_and_only_once(app_client, login):
    h = login("sara.khan@example.com")
    assert app_client.post("/v1/me/orders/QC-10008/cancel", headers=h).json()["ok"] is True
    again = app_client.post("/v1/me/orders/QC-10008/cancel", headers=h).json()
    assert again["ok"] is False and again["code"] == "NOT_CANCELLABLE"
    h2 = login("asha.rao@example.com")
    assert app_client.post("/v1/me/orders/QC-10001/cancel", headers=h2).json()["code"] == "NOT_CANCELLABLE"  # shipped


def test_address_change_rules(app_client, login):
    h = login("asha.rao@example.com")
    ok = app_client.patch("/v1/me/orders/QC-10009/address", headers=h, json={"address": "7 Test Street, Pune 411001"})
    assert ok.json()["ok"] is True
    shipped = app_client.patch(
        "/v1/me/orders/QC-10001/address", headers=h, json={"address": "7 Test Street, Pune 411001"}
    )
    assert shipped.json()["code"] == "NOT_EDITABLE"
    assert app_client.get("/v1/me/orders/QC-10009", headers=h).json()["shipping_address"].startswith("7 Test Street")


def test_high_value_return_needs_human_then_approved(app_client, login, agent_headers):
    h = login("asha.rao@example.com")
    elig = app_client.get("/v1/me/orders/QC-10010/return-eligibility", headers=h).json()
    assert elig["eligible"] and elig["needs_human_approval"] and elig["refund_amount"] == 138.0
    res = app_client.post("/v1/me/orders/QC-10010/return", headers=h, json={"reason": "Headphones too tight"}).json()
    assert res["ok"] and res["status"] == "pending_approval"
    # a second request is blocked
    assert app_client.post("/v1/me/orders/QC-10010/return", headers=h, json={"reason": "again"}).json()["ok"] is False
    pending = app_client.get("/v1/returns", params={"status": "pending_approval"}, headers=agent_headers).json()
    assert any(r["return_id"] == res["return_id"] for r in pending)
    order = app_client.get("/v1/me/orders/QC-10010", headers=h).json()
    assert order["return_status"] == "pending_approval" and order["status"] == "delivered"
    done = app_client.post(
        f"/v1/returns/{res['return_id']}/decision",
        json={"approve": True, "decided_by": "spoofed"},
        headers=agent_headers,
    ).json()
    assert done["status"] == "approved" and done["decided_by"] == "Priya Menon"  # identity comes from the token
    assert app_client.get("/v1/me/orders/QC-10010", headers=h).json()["status"] == "refund_pending"
    assert (
        app_client.post(
            f"/v1/returns/{res['return_id']}/decision", json={"approve": False}, headers=agent_headers
        ).json()["code"]
        == "ALREADY_DECIDED"
    )


def test_low_value_return_is_auto_approved_and_window_enforced(app_client, login):
    h = login("asha.rao@example.com")
    res = app_client.post("/v1/me/orders/QC-10002/return", headers=h, json={"reason": "Lamp arrived scratched"}).json()
    assert res["ok"] and res["status"] == "approved"  # $84.50 <= threshold
    h3 = login("ravi.kumar@example.com")
    expired = app_client.post("/v1/me/orders/QC-10003/return", headers=h3, json={"reason": "late"}).json()
    assert expired["ok"] is False and expired["reason_code"] == "window_expired"


def test_ids_are_sequential_and_console_endpoints(app_client, agent_headers):
    payload = {"ticket_type": "other", "subject": "Seq test", "description": "seq"}
    a = app_client.post("/v1/tickets", json=payload).json()["ticket_id"]
    b = app_client.post("/v1/tickets", json=payload).json()["ticket_id"]
    assert int(b.split("-")[1]) == int(a.split("-")[1]) + 1
    assert (
        app_client.patch(f"/v1/tickets/{a}", json={"status": "resolved"}, headers=agent_headers).json()["status"]
        == "resolved"
    )
    assert app_client.patch(f"/v1/tickets/{a}", json={"status": "bogus"}, headers=agent_headers).status_code == 422
    ov = app_client.get("/v1/console/overview", headers=agent_headers).json()
    assert ov["tickets_total"] >= 2 and "returns_pending" in ov
    assert app_client.get("/health").json()["database"]["backend"] in {"sqlite", "postgresql"}
