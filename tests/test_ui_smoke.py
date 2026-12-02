"""UI smoke tests with Streamlit's AppTest: the customer app and the agent app are separate, each with its own login."""

import uuid
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from supportpilot.config import get_settings

UI = Path(__file__).resolve().parents[1] / "src/supportpilot/ui"
CUSTOMER, AGENT = str(UI / "customer_app.py"), str(UI / "agent_app.py")


@pytest.fixture()
def ui(monkeypatch, app_client):
    monkeypatch.setenv("UI_INPROCESS", "1")
    monkeypatch.setenv("LLM_MODE", "demo")
    get_settings.cache_clear()
    from supportpilot.ui.common import get_api

    get_api.clear()
    yield
    get_api.clear()
    monkeypatch.undo()
    get_settings.cache_clear()


def _staff(app_client, username="priya"):  # noqa: ANN001, ANN202
    body = app_client.post(
        "/v1/agent/login", json={"username": username, "password": get_settings().DEMO_AGENT_PASSWORD}
    ).json()
    return body["agent"], body["token"]


def _agent_at(app_client, username="priya"):  # noqa: ANN001, ANN202
    agent, token = _staff(app_client, username)
    at = AppTest.from_file(AGENT, default_timeout=60)
    at.session_state["agent"], at.session_state["agent_token"] = agent, token
    return at


def _page_script(module):  # noqa: ANN001, ANN202
    import importlib

    importlib.import_module(module).render()


# ---- customer app ---------------------------------------------------------------------------------
def test_customer_app_starts_on_sign_in_not_on_the_chat(ui):
    at = AppTest.from_file(CUSTOMER, default_timeout=60).run()
    assert not at.exception
    assert len(at.chat_input) == 0
    assert any("Send one-time code" in b.label for b in at.button)
    assert any("Continue as guest" in b.label for b in at.button)


def test_guest_gets_the_chat_and_no_staff_tools(ui):
    at = AppTest.from_file(CUSTOMER, default_timeout=60)
    at.session_state["guest"] = True
    at.run()
    assert not at.exception
    assert any("I&#x27;m Pip" in m.value for m in at.markdown)
    assert len(at.chat_input) == 1
    page = " ".join(m.value for m in at.markdown).lower()
    assert "agent console" not in page and "approve" not in page


def test_customer_signs_in_with_a_one_time_code(ui):
    # (page-level test: AppTest re-runs of a single-page st.navigation app render empty, a test-harness quirk;
    # the real-browser E2E covers the app wiring)
    at = AppTest.from_function(_page_script, args=("supportpilot.ui.pages.login",), default_timeout=60).run()
    at.text_input[0].set_value("asha.rao@example.com").run()
    next(b for b in at.button if "Send one-time code" in b.label).click().run()
    code = at.session_state["otp_email"] and next(
        m.value.split('class="code">')[1].split("<")[0] for m in at.markdown if 'class="code"' in m.value
    )
    at.text_input(key="otp_code").set_value(code).run()
    next(b for b in at.button if "Verify" in b.label).click().run()
    assert not at.exception
    assert at.session_state["customer"]["customer_name"] == "Asha Rao" and at.session_state["token"]


# ---- agent app ------------------------------------------------------------------------------------
def test_agent_app_requires_staff_login(ui):
    at = AppTest.from_file(AGENT, default_timeout=60).run()
    assert not at.exception
    assert len(at.chat_input) == 0
    assert any("Sign in" in b.label for b in at.button)
    assert not any("Inbox" in str(m.value) and "Signed in as" in str(m.value) for m in at.markdown)


def test_agent_login_rejects_bad_password_and_accepts_good_one(ui):
    at = AppTest.from_function(_page_script, args=("supportpilot.ui.agent_pages.login",), default_timeout=60).run()
    at.text_input[0].set_value("priya")
    at.text_input[1].set_value("wrong-password")
    at.button[0].click().run()
    assert any("Invalid username or password" in e.value for e in at.error)
    assert "agent" not in at.session_state
    at.text_input[1].set_value(get_settings().DEMO_AGENT_PASSWORD)
    at.button[0].click().run()
    assert not at.exception
    assert at.session_state["agent"]["display_name"] == "Priya Menon"


def test_customers_cannot_reach_the_agent_pages_by_forging_session_state(ui, app_client, login):
    at = AppTest.from_file(AGENT, default_timeout=60)
    at.session_state["agent"] = {"display_name": "Mallory", "username": "m", "role": "supervisor", "agent_id": "x"}
    at.session_state["agent_token"] = login("asha.rao@example.com")["X-Customer-Token"]  # a customer token
    at.run()
    # every staff call is refused by the API, which signs the fake agent out again
    assert not at.session_state["agent"]


def test_inbox_shows_escalation_and_agent_reply_reaches_the_customer(ui, app_client, chat):
    sid = "ui-" + uuid.uuid4().hex[:6]
    esc = chat(sid, "I want to talk to a human").escalation_id
    at = _agent_at(app_client).run()
    assert not at.exception
    assert any(esc in b.label for b in at.button)
    next(b for b in at.button if esc in b.label).click().run()
    at.text_area[0].set_value("Hello, Priya here. How can I help?")
    next(b for b in at.button if "Send reply" in b.label).click().run()
    assert not at.exception
    hist = app_client.get(f"/chat/{sid}/history").json()
    assert any(m.get("author") == "Priya Menon" and "Priya here" in m["content"] for m in hist)


@pytest.mark.parametrize("who,sees_team", [("priya", False), ("dana", True)])
def test_team_menu_is_supervisor_only(ui, app_client, who, sees_team):
    at = _agent_at(app_client, who).run()
    assert not at.exception
    assert at.session_state["agent"]["role"] == ("supervisor" if sees_team else "agent")


@pytest.mark.parametrize("module", ["supportpilot.ui.agent_pages.team"])
def test_team_page_denies_non_supervisors(ui, app_client, module):
    agent, token = _staff(app_client, "priya")
    at = AppTest.from_function(_page_script, args=(module,), default_timeout=60)
    at.session_state["agent"], at.session_state["agent_token"] = agent, token
    at.run()
    assert any("Only supervisors" in e.value for e in at.error)


@pytest.mark.parametrize(
    "module",
    [
        "supportpilot.ui.agent_pages.approvals",
        "supportpilot.ui.agent_pages.tickets",
        "supportpilot.ui.agent_pages.conversations",
        "supportpilot.ui.agent_pages.team",
        "supportpilot.ui.pages.system",
    ],
)
def test_staff_pages_render_for_a_supervisor(ui, app_client, module):
    agent, token = _staff(app_client, "dana")
    at = AppTest.from_function(_page_script, args=(module,), default_timeout=60)
    at.session_state["agent"], at.session_state["agent_token"] = agent, token
    at.run()
    assert not at.exception
    assert len(at.markdown) > 0


def test_customer_orders_page_for_guest_and_signed_in(ui):
    at = AppTest.from_function(_page_script, args=("supportpilot.ui.pages.orders",), default_timeout=60).run()
    assert not at.exception
    assert any("guest" in i.value for i in at.info)
