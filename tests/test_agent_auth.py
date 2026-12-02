"""Staff accounts: separate login, role-bearing tokens, and a console that customers and anonymous callers cannot use."""

import uuid

import pytest

from supportpilot.config import get_settings
from supportpilot.services.agent_auth import hash_password, read_agent_token, verify_password

STAFF_ROUTES = [
    ("get", "/v1/console/overview"),
    ("get", "/v1/console/escalations"),
    ("get", "/v1/console/sessions"),
    ("get", "/v1/returns"),
    ("get", "/v1/tickets"),
    ("get", "/v1/agent/me"),
]


@pytest.fixture()
def demo_mode(monkeypatch):  # noqa: ANN001, ANN201
    monkeypatch.setenv("LLM_MODE", "demo")
    get_settings.cache_clear()
    yield
    monkeypatch.undo()
    get_settings.cache_clear()


def _login(client, username="priya", password=None):  # noqa: ANN001, ANN202
    pw = password if password is not None else get_settings().DEMO_AGENT_PASSWORD
    return client.post("/v1/agent/login", json={"username": username, "password": pw})


def test_demo_staff_exist_and_login_returns_role(app_client):
    res = _login(app_client, "dana")
    assert res.status_code == 200
    body = res.json()
    assert body["agent"]["role"] == "supervisor" and body["agent"]["display_name"] == "Dana Fernandes"
    assert read_agent_token(body["token"])["role"] == "supervisor"


def test_wrong_password_and_unknown_user_look_identical(app_client):
    bad = _login(app_client, "rahul", "nope")
    unknown = _login(app_client, "nobody", "nope")
    assert bad.status_code == unknown.status_code == 401
    assert bad.json() == unknown.json()


def _reset_rahul():  # noqa: ANN202
    from supportpilot.db.models import Agent
    from supportpilot.db.session import SessionLocal

    with SessionLocal() as s:
        a = s.get(Agent, "AGT-002")
        a.locked_until, a.failed_attempts, a.active = None, 0, True
        s.commit()


def test_account_locks_after_repeated_failures_then_good_password_still_refused(app_client):
    _reset_rahul()
    for _ in range(get_settings().AGENT_MAX_ATTEMPTS - 1):
        assert _login(app_client, "rahul", "wrong").status_code == 401
    assert _login(app_client, "rahul", "wrong").status_code in (401, 429)  # the attempt that trips the lock
    locked = _login(app_client, "rahul")  # correct password, but locked
    assert locked.status_code == 429 and locked.json()["code"] == "ACCOUNT_LOCKED"
    _reset_rahul()
    assert _login(app_client, "rahul").status_code == 200


@pytest.mark.parametrize(("method", "path"), STAFF_ROUTES)
def test_console_routes_reject_anonymous_callers(app_client, method, path):
    res = getattr(app_client, method)(path)  # service API key only, no agent token
    assert res.status_code == 401 and res.json()["code"] == "AGENT_LOGIN_REQUIRED"


@pytest.mark.parametrize(("method", "path"), STAFF_ROUTES)
def test_customer_token_cannot_open_the_console(app_client, login, method, path):
    customer = login("asha.rao@example.com")  # {"X-Customer-Token": ...}
    stolen = {"X-Agent-Token": customer["X-Customer-Token"]}
    assert getattr(app_client, method)(path, headers=stolen).status_code == 401


def test_agent_token_cannot_act_as_a_customer(app_client, agent_headers):
    as_customer = {"X-Customer-Token": agent_headers["X-Agent-Token"]}
    assert app_client.get("/v1/me/orders", headers=as_customer).status_code == 401


def test_tampered_or_expired_tokens_are_rejected(app_client, agent_headers, monkeypatch):
    good = agent_headers["X-Agent-Token"]
    payload, sig = good.rsplit(".", 1)
    assert app_client.get("/v1/agent/me", headers={"X-Agent-Token": f"{payload}.{'0' * len(sig)}"}).status_code == 401
    assert app_client.get("/v1/agent/me", headers={"X-Agent-Token": "junk"}).status_code == 401
    import time

    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + get_settings().AGENT_TOKEN_TTL_S + 5)
    assert app_client.get("/v1/agent/me", headers=agent_headers).status_code == 401


def test_deactivated_agent_loses_access_immediately(app_client):
    _reset_rahul()
    token = {"X-Agent-Token": _login(app_client, "rahul").json()["token"]}
    assert app_client.get("/v1/agent/me", headers=token).status_code == 200
    from supportpilot.db.models import Agent
    from supportpilot.db.session import SessionLocal

    with SessionLocal() as s:
        s.get(Agent, "AGT-002").active = False
        s.commit()
    assert app_client.get("/v1/agent/me", headers=token).status_code == 401
    with SessionLocal() as s:
        s.get(Agent, "AGT-002").active = True
        s.commit()


def test_team_page_is_supervisor_only_and_never_leaks_hashes(app_client, agent_headers):
    assert app_client.get("/v1/agents", headers=agent_headers).status_code == 403  # priya is an agent
    sup = {"X-Agent-Token": _login(app_client, "dana").json()["token"]}
    res = app_client.get("/v1/agents", headers=sup)
    assert res.status_code == 200 and {a["username"] for a in res.json()} >= {"priya", "rahul", "dana"}
    assert "password" not in res.text and "scrypt" not in res.text


def test_passwords_are_salted_scrypt_hashes():
    a, b = hash_password("QuickCart!2026"), hash_password("QuickCart!2026")
    assert a != b and a.startswith("scrypt$") and "QuickCart" not in a
    assert verify_password("QuickCart!2026", a) and not verify_password("quickcart!2026", a)
    assert not verify_password("x", "garbage")


def test_agent_actions_are_attributed_to_the_signed_in_agent(app_client, agent_headers, chat):
    sid = "a-" + uuid.uuid4().hex[:6]
    esc = chat(sid, "I want to talk to a human").escalation_id
    inbox = app_client.get("/v1/console/escalations", headers=agent_headers).json()
    row = next(e for e in inbox if e["escalation_id"] == esc)
    assert row["status"] == "pending" and row["assigned_to"] is None and row["session_id"] == sid
    taken = app_client.patch(f"/v1/escalations/{esc}", json={"status": "in_progress"}, headers=agent_headers).json()
    assert taken["assigned_to"] == "Priya Menon"
    sup = {"X-Agent-Token": _login(app_client, "dana").json()["token"]}
    resolved = app_client.patch(f"/v1/escalations/{esc}", json={"status": "resolved"}, headers=sup).json()
    assert resolved["assigned_to"] == "Priya Menon"  # the first handler stays on the record


def test_two_way_chat_between_customer_and_agent(demo_mode, app_client, agent_headers, chat):
    sid = "t-" + uuid.uuid4().hex[:6]
    esc = chat(sid, "I want to talk to a human").escalation_id
    assert esc
    reply = app_client.post(
        f"/v1/console/sessions/{sid}/reply", json={"text": "Hi, Priya here."}, headers=agent_headers
    )
    assert reply.status_code == 200
    quiet = chat(sid, "my order is QC-10001, thanks")  # customer answers; the bot stays silent
    assert quiet.handoff_active and quiet.reply == ""
    thread = app_client.get(f"/v1/console/sessions/{sid}", headers=agent_headers).json()
    roles = [(m["role"], bool(m["meta"].get("human"))) for m in thread]
    assert ("assistant", True) in roles and roles[-1] == ("user", False)  # agent reply, then the customer's answer
    assert any(m["content"] == "my order is QC-10001, thanks" for m in thread)
    inbox = {e["escalation_id"]: e for e in app_client.get("/v1/console/escalations", headers=agent_headers).json()}
    assert inbox[esc]["last_role"] == "user"  # inbox shows the customer is waiting for the agent
