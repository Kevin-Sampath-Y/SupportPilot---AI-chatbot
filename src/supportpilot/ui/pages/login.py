"""Customer sign-in: email one-time code, or continue as a guest."""

import streamlit as st

from supportpilot.ui import theme
from supportpilot.ui.common import BackendError, api_down_banner, get_api

DEMO_ACCOUNTS = {
    "Asha Rao (4 orders)": "asha.rao@example.com",
    "Ravi Kumar": "ravi.kumar@example.com",
    "Meera Iyer": "meera.iyer@example.com",
}


def render() -> None:
    """Sign-in page shown before the chat."""
    ss, api = st.session_state, get_api()
    ss.setdefault("otp_email", "")
    st.markdown(
        theme.hero("Welcome to QuickCart Support", "Sign in to chat about your orders, or continue as a guest.", "🛍️"),
        unsafe_allow_html=True,
    )
    left, right = st.columns([3, 2], gap="large")
    with left:
        st.markdown('<div class="sec">Sign in with a one-time code</div>', unsafe_allow_html=True)
        pick = st.selectbox(
            "Demo customer", ["-", *DEMO_ACCOUNTS], help="Synthetic demo customers; pick one to fill the email."
        )
        email = st.text_input(
            "Email address", value=DEMO_ACCOUNTS.get(pick, ss.otp_email), placeholder="you@example.com"
        )
        if st.button("Send one-time code", type="primary", disabled=not email):
            try:
                status, _ = api.call("POST", "/v1/auth/otp/request", json={"email": email})
                if status == 202:
                    ss.otp_email = email
                else:
                    st.error("Couldn't send a code. Please check the address and try again.")
            except BackendError as exc:
                api_down_banner(exc)
        if ss.otp_email:
            try:
                _, inbox = api.call("GET", "/v1/dev/inbox", params={"email": ss.otp_email})
                st.markdown(theme.mail_card(ss.otp_email, (inbox or {}).get("code")), unsafe_allow_html=True)
            except BackendError:
                pass
            code = st.text_input("6-digit code", max_chars=6, key="otp_code")
            if st.button("Verify and sign in", disabled=len(code) != 6):
                status, body = api.call("POST", "/v1/auth/otp/verify", json={"email": ss.otp_email, "code": code})
                if status == 200:
                    ss.token, ss.customer, ss.otp_email = body["token"], body, ""
                    st.rerun()
                else:
                    st.error("That code is invalid or has expired.")
    with right:
        st.markdown('<div class="sec">No account?</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="card"><b>Continue as a guest</b><div class="hint" style="margin-top:4px">Ask about policies, or look up '
            "a single order with its order number and the email you used. Changes and order history need a sign-in.</div></div>",
            unsafe_allow_html=True,
        )
        if st.button("Continue as guest", use_container_width=True):
            ss.guest = True
            st.rerun()
        st.markdown(
            '<p class="hint">Demo build: the one-time code is shown on screen instead of being emailed. All customers and orders are synthetic.</p>',
            unsafe_allow_html=True,
        )
