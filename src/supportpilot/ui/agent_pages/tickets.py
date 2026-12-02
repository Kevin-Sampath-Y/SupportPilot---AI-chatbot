"""Tickets: browse and move tickets through their lifecycle."""

import streamlit as st

from supportpilot.ui import theme
from supportpilot.ui.common import BackendError, agent_call, api_down_banner

STATES = ["open", "in_progress", "resolved", "closed"]


def render() -> None:
    """Ticket list with inline status changes."""
    st.markdown(theme.hero("Tickets", "Everything the bot or an agent has opened.", "🎫"), unsafe_allow_html=True)
    try:
        _, tickets = agent_call("GET", "/v1/tickets")
    except BackendError as exc:
        api_down_banner(exc)
        return
    st.markdown(f'<div class="sec">Recent tickets ({len(tickets)})</div>', unsafe_allow_html=True)
    if not tickets:
        st.info("No tickets yet.")
    for t in tickets[:30]:
        a, b, c = st.columns([5, 2, 1])
        a.markdown(
            f"**{t['ticket_id']}** · {t['subject']}  \n<span class='hint'>{t['ticket_type']} · order {t.get('order_id') or '-'}</span>",
            unsafe_allow_html=True,
        )
        new = b.selectbox(
            "Status", STATES, index=STATES.index(t["status"]), key=f"ts-{t['ticket_id']}", label_visibility="collapsed"
        )
        if new != t["status"]:
            agent_call("PATCH", f"/v1/tickets/{t['ticket_id']}", json={"status": new})
            st.rerun()
        c.markdown(
            theme.chip(t["priority"], "bad" if t["priority"] in ("high", "urgent") else ""), unsafe_allow_html=True
        )
