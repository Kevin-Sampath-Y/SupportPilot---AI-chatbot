"""Staff sign-in."""

import streamlit as st

from supportpilot.config import get_settings
from supportpilot.ui import theme
from supportpilot.ui.common import BackendError, api_down_banner, get_api


def render() -> None:
    """Username + password form. Staff accounts live in the database; customers cannot sign in here."""
    ss = st.session_state
    st.markdown(
        theme.hero("Agent workspace", "Sign in with your staff account to handle chats, approvals and tickets.", "🎧"),
        unsafe_allow_html=True,
    )
    if ss.get("agent_notice"):
        st.warning(ss.pop("agent_notice"))
    left, right = st.columns([2, 3], gap="large")
    with left, st.form("agent-login"):
        username = st.text_input("Username", placeholder="e.g. priya", autocomplete="username")
        password = st.text_input("Password", type="password", autocomplete="current-password")
        if st.form_submit_button("Sign in", type="primary", use_container_width=True):
            try:
                status, body = get_api().call(
                    "POST", "/v1/agent/login", json={"username": username.strip(), "password": password}
                )
            except BackendError as exc:
                api_down_banner(exc)
                return
            if status == 200:
                ss.agent, ss.agent_token = body["agent"], body["token"]
                st.rerun()
            elif status == 429:
                st.error("Too many failed attempts. This account is locked for a few minutes.")
            else:
                st.error("Invalid username or password.")
    with right:
        s = get_settings()
        if s.APP_ENV != "production":
            st.markdown(
                '<div class="card"><b>Demo staff accounts</b><div class="hint" style="margin-top:6px">'
                f"<b>priya</b> and <b>rahul</b> (agents) · <b>dana</b> (supervisor)<br>Password for all three: "
                f"<code>{s.DEMO_AGENT_PASSWORD}</code><br>Shown only because APP_ENV is not <i>production</i>. "
                "Supervisors also get a Team page.</div></div>",
                unsafe_allow_html=True,
            )
        st.markdown(
            '<p class="hint">Looking for the customer chat? It is a separate app, on its own address.</p>',
            unsafe_allow_html=True,
        )
