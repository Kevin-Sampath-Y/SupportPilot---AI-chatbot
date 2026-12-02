"""QuickCart customer app (what a shopper sees). Run: streamlit run src/supportpilot/ui/customer_app.py --server.port 8501

The staff workspace is a separate app (agent_app.py) with its own login; the two only meet through the API.
"""

import streamlit as st

from supportpilot.ui import theme
from supportpilot.ui.common import get_api, health

st.set_page_config(page_title="QuickCart Support", page_icon="✦", layout="wide", initial_sidebar_state="expanded")
st.markdown(theme.CSS, unsafe_allow_html=True)

from supportpilot.ui.pages import chat, login, orders  # noqa: E402

ss = st.session_state
ss.setdefault("token", None)
ss.setdefault("customer", None)
ss.setdefault("guest", False)
get_api()

if ss.token or ss.guest:
    pages = [
        st.Page(chat.render, title="Chat with Pip", icon="💬", url_path="chat", default=True),
        st.Page(orders.render, title="My orders", icon="📦", url_path="orders"),
    ]
else:
    pages = [st.Page(login.render, title="Sign in", icon="🔐", url_path="login", default=True)]

with st.sidebar:
    st.markdown("### ✦ QuickCart Support")
    st.caption("Chat with Pip · a human is always one step away")
nav = st.navigation(pages)
if ss.token or ss.guest:
    with st.sidebar:
        if ss.customer:
            st.markdown(theme.customer_card(ss.customer), unsafe_allow_html=True)
            if st.button("Sign out", use_container_width=True):
                for k in ("token", "customer", "messages", "pending", "queued", "session_id"):
                    ss.pop(k, None)
                ss.guest = False
                ss.synced, ss.escalated = 0, False
                st.rerun()
        else:
            st.caption("Browsing as a guest. Sign in to see your order history and make changes.")
            if st.button("Sign in", use_container_width=True):
                ss.guest = False
                st.rerun()
    if health() is None:
        st.sidebar.markdown(theme.chip("Service unavailable", "bad"), unsafe_allow_html=True)
nav.run()
