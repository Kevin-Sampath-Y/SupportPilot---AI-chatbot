"""Conversations: read-only transcripts of every chat, with how the bot answered."""

import streamlit as st

from supportpilot.ui import theme
from supportpilot.ui.common import BackendError, agent_call, api_down_banner


def render() -> None:
    """Pick a chat session and read it with per-turn metadata."""
    st.markdown(
        theme.hero("Conversations", "Read-only transcripts, including how Pip answered.", "📜"), unsafe_allow_html=True
    )
    try:
        _, sessions = agent_call("GET", "/v1/console/sessions")
    except BackendError as exc:
        api_down_banner(exc)
        return
    if not sessions:
        st.info("No conversations yet.")
        return
    pick = st.selectbox("Conversation", [s["session_id"] for s in sessions])
    _, rows = agent_call("GET", f"/v1/console/sessions/{pick}")
    for r in rows:
        meta = r.get("meta") or {}
        if r["role"] == "user":
            who, avatar = "assistant", "🧑"
        elif meta.get("human"):
            who, avatar = "user", "🎧"
        else:
            who, avatar = "assistant", "✨"
        with st.chat_message(who, avatar=avatar):
            if meta.get("human"):
                st.markdown(f'<span class="chip info">🎧 {meta.get("agent", "Agent")}</span>', unsafe_allow_html=True)
            st.markdown(r["content"])
            if meta.get("engine"):
                tools = ", ".join(t["tool"] for t in meta.get("tools", [])) or "no tools"
                st.caption(
                    f"{meta.get('engine')} · {meta.get('latency_ms')} ms · fact-check {str(meta.get('fact_check')).split(':')[0]} · {tools}"
                )
