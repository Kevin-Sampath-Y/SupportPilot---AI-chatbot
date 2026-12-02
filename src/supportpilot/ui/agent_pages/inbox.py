"""Inbox: escalated chats as a live two-pane workspace (list on the left, conversation on the right).

The customer's chat lives in a different app. Everything here goes through the API: the agent's reply is stored in the
chat log, the customer app picks it up, and the customer's answer shows up here on the next refresh (every 3 s).
"""

from datetime import UTC, datetime

import streamlit as st

from supportpilot.ui import theme
from supportpilot.ui.common import BackendError, agent_call, api_down_banner

STATUS_KIND = {"pending": "warn", "in_progress": "info", "resolved": "ok"}
FILTERS = {"open": "Open", "mine": "Mine", "all": "All"}


def _ago(iso: str | None) -> str:
    if not iso:
        return ""
    then = datetime.fromisoformat(iso)
    if then.tzinfo is None:
        then = then.replace(tzinfo=UTC)
    secs = max(int((datetime.now(UTC) - then).total_seconds()), 0)
    if secs < 60:
        return "just now"
    if secs < 3600:
        return f"{secs // 60} min ago"
    if secs < 86400:
        return f"{secs // 3600} h ago"
    return f"{secs // 86400} d ago"


def _waiting(e: dict) -> bool:
    """The customer spoke last on a chat that is not resolved: they are waiting for a person."""
    return e["status"] != "resolved" and e.get("last_role") == "user"


def _visible(rows: list[dict], flt: str, me: str) -> list[dict]:
    if flt == "open":
        rows = [e for e in rows if e["status"] != "resolved"]
    elif flt == "mine":
        rows = [e for e in rows if e.get("assigned_to") == me and e["status"] != "resolved"]
    # customers who are waiting first, resolved last, then most recent activity
    rows = sorted(rows, key=lambda e: e.get("last_message_at") or "", reverse=True)
    return sorted(rows, key=lambda e: (not _waiting(e), e["status"] == "resolved"))


@st.fragment(run_every=4)
def _queue() -> None:
    """Left pane: refreshes by itself so new escalations and customer replies appear without a click."""
    ss = st.session_state
    _, rows = agent_call("GET", "/v1/console/escalations")
    flt = (
        st.segmented_control("Show", list(FILTERS), default="open", format_func=FILTERS.get, key="inbox_filter")
        or "open"
    )
    shown = _visible(rows, flt, ss.agent["display_name"])
    if not shown:
        st.info("Nothing here. New hand-offs from the customer chat appear automatically.")
    for e in shown:
        sel = ss.get("sel") == e["escalation_id"]
        tag = "🟡 waiting · " if _waiting(e) else ""
        who = e.get("assigned_to") or "unassigned"
        label = f"{tag}{e['escalation_id']} · {e['status'].replace('_', ' ')}\n{e['reason'].replace('_', ' ')[:38]} · {who} · {_ago(e.get('last_message_at'))}"
        if st.button(
            label, key=f"pick-{e['escalation_id']}", use_container_width=True, type="primary" if sel else "secondary"
        ):
            ss.sel = e["escalation_id"]
            st.rerun()


@st.fragment(run_every=3)
def _thread(session_id: str, me: str) -> None:
    """Right pane transcript: polls the API so the customer's replies appear live."""
    try:
        status, msgs = agent_call("GET", f"/v1/console/sessions/{session_id}")
    except BackendError:
        st.warning("Connection lost. Retrying…")
        return
    if status != 200:
        return
    st.markdown('<span class="chip live"><span class="dot"></span> live</span>', unsafe_allow_html=True)
    with st.container(height=440, border=False):
        for m in msgs[-60:]:
            meta = m.get("meta") or {}
            if m["role"] == "user":
                with st.chat_message("assistant", avatar="🧑"):
                    st.markdown(f"**Customer**  \n{m['content']}")
            elif meta.get("human"):
                mine = meta.get("agent") == me
                with st.chat_message("user" if mine else "assistant", avatar="🎧"):
                    st.markdown(f"**{meta.get('agent', 'Agent')}{' (you)' if mine else ''}**  \n{m['content']}")
            else:
                with st.chat_message("assistant", avatar="✨"):
                    st.caption("Pip · AI assistant")
                    st.markdown(m["content"])


def _detail(e: dict) -> None:
    ss = st.session_state
    me = ss.agent["display_name"]
    st.markdown(
        theme.chip(e["status"].replace("_", " "), STATUS_KIND.get(e["status"], ""))
        + theme.chip(f"sentiment: {e['sentiment']}")
        + theme.chip(f"order {e['order_id']}" if e.get("order_id") else "no order")
        + (theme.chip(f"ticket {e['ticket_id']}", "vio") if e.get("ticket_id") else "")
        + theme.chip(f"handled by {e['assigned_to']}" if e.get("assigned_to") else "unassigned", "info"),
        unsafe_allow_html=True,
    )
    with st.expander("Case summary from Pip", expanded=False):
        st.code(e["summary"], language="text")
        if e.get("customer_email"):
            st.caption(f"Customer: {e['customer_email']}")
    a, b, _ = st.columns([1, 1, 3])
    if e["status"] == "pending" and a.button("Take over", type="primary", use_container_width=True, key="take"):
        agent_call("PATCH", f"/v1/escalations/{e['escalation_id']}", json={"status": "in_progress"})
        st.rerun()
    if e["status"] != "resolved" and b.button("Resolve", use_container_width=True, key="resolve"):
        agent_call("PATCH", f"/v1/escalations/{e['escalation_id']}", json={"status": "resolved"})
        st.rerun()
    _thread(e["session_id"], me)
    if e["status"] == "resolved":
        st.success("Resolved. The customer's chat is back with Pip.")
        return
    with st.form(f"reply-{e['escalation_id']}", clear_on_submit=True):
        text = st.text_area(
            "Reply to the customer",
            height=90,
            placeholder="Type your reply. Pip stays quiet while you handle the chat.",
        )
        if st.form_submit_button("Send reply", type="primary") and text.strip():
            status, body = agent_call(
                "POST", f"/v1/console/sessions/{e['session_id']}/reply", json={"text": text.strip()}
            )
            if status == 200:
                st.rerun()
            else:
                st.error((body or {}).get("message", "Could not send the reply."))


def render() -> None:
    """Inbox page."""
    ss = st.session_state
    st.markdown(
        theme.hero("Inbox", f"Signed in as {ss.agent['display_name']} · customers who need a person land here.", "📥"),
        unsafe_allow_html=True,
    )
    try:
        _, ov = agent_call("GET", "/v1/console/overview")
        _, rows = agent_call("GET", "/v1/console/escalations")
    except BackendError as exc:
        api_down_banner(exc)
        return
    cols = st.columns(4)
    for col, (v, label) in zip(
        cols,
        [
            (ov["escalations_pending"], "Waiting for an agent"),
            (sum(1 for e in rows if _waiting(e)), "Customers waiting on a reply"),
            (ov["returns_pending"], "Approvals"),
            (ov["tickets_open"], "Open tickets"),
        ],
        strict=True,
    ):
        col.markdown(theme.kpi(v, label), unsafe_allow_html=True)
    by_id = {e["escalation_id"]: e for e in rows}
    if ss.get("sel") not in by_id:
        open_rows = _visible(rows, "open", "")
        ss.sel = open_rows[0]["escalation_id"] if open_rows else None
    left, right = st.columns([2, 5], gap="medium")
    with left:
        _queue()
    with right:
        if ss.sel:
            _detail(by_id[ss.sel])
        else:
            st.info("No conversation selected. When a customer asks for a human, it shows up in the list.")
