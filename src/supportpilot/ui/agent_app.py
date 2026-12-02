"""QuickCart staff workspace (what a support agent sees). Run: streamlit run src/supportpilot/ui/agent_app.py --server.port 8502

Separate from the customer app: its own sign-in (username + password), its own session, its own look.
"""

import streamlit as st

from supportpilot.ui import theme
from supportpilot.ui.common import get_api, health, status_chips

st.set_page_config(
    page_title="SupportPilot · Agent workspace", page_icon="🎧", layout="wide", initial_sidebar_state="expanded"
)
st.markdown(theme.CSS + theme.AGENT_CSS, unsafe_allow_html=True)

from supportpilot.ui.agent_pages import approvals, conversations, inbox, login, team, tickets  # noqa: E402
from supportpilot.ui.pages import system  # noqa: E402

ss = st.session_state
ss.setdefault("agent", None)
ss.setdefault("agent_token", None)
get_api()

if ss.agent and ss.agent_token:
    pages = [
        st.Page(inbox.render, title="Inbox", icon="📥", url_path="inbox", default=True),
        st.Page(approvals.render, title="Approvals", icon="✅", url_path="approvals"),
        st.Page(tickets.render, title="Tickets", icon="🎫", url_path="tickets"),
        st.Page(conversations.render, title="Conversations", icon="📜", url_path="conversations"),
    ]
    if ss.agent["role"] == "supervisor":
        pages.append(st.Page(team.render, title="Team", icon="👥", url_path="team"))
    pages.append(st.Page(system.render, title="System", icon="⚙️", url_path="system"))
else:
    pages = [st.Page(login.render, title="Staff sign-in", icon="🔐", url_path="login", default=True)]

with st.sidebar:
    st.markdown('### 🎧 SupportPilot <span class="staffbadge">Staff</span>', unsafe_allow_html=True)
    st.caption("QuickCart · agent workspace")
nav = st.navigation(pages)
if ss.agent:
    with st.sidebar:
        st.markdown(theme.agent_card(ss.agent), unsafe_allow_html=True)
        if st.button("Sign out", use_container_width=True):
            ss.agent = ss.agent_token = None
            st.rerun()
        st.markdown(status_chips(health()), unsafe_allow_html=True)
nav.run()
