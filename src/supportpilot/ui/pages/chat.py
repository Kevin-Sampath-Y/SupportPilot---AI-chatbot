"""Customer chat page: streaming replies, rich cards, confirm-before-acting buttons, sign-in, human hand-off."""

import uuid

import streamlit as st

from supportpilot.ui import theme
from supportpilot.ui.common import BackendError, api_down_banner, get_api

SUGGESTIONS = [
    ("📍 Where's my order?", "Where is QC-10001? My email is asha.rao@example.com"),
    ("🧾 Multi-order check", "Check QC-10001 and QC-10002 for me - asha.rao@example.com"),
    ("↩️ Return policy", "What is your return policy and how long do refunds take?"),
    (
        "😡 Angry customer",
        "This is ridiculous, my order QC-10004 is late again and nobody answers! meera.iyer@example.com",
    ),
    ("🙋 Talk to a human", "I'd like to talk to a human agent please"),
]
TOOL_LABEL = {
    "lookup_order": "Looking up the order",
    "list_my_orders": "Loading your order history",
    "search_knowledge_base": "Searching our policies",
    "check_return_eligibility": "Checking the return policy",
    "propose_action": "Preparing the change",
    "create_support_ticket": "Opening a ticket",
    "get_ticket_status": "Checking the ticket",
    "escalate_to_human": "Handing over to a human",
    "execute_action": "Carrying out your confirmed action",
}


def _init() -> None:
    ss = st.session_state
    ss.setdefault("session_id", f"web-{uuid.uuid4().hex[:10]}")
    ss.setdefault("messages", [])
    ss.setdefault("token", None)
    ss.setdefault("customer", None)
    ss.setdefault("queued", None)
    ss.setdefault("pending", None)
    ss.setdefault("synced", 0)
    ss.setdefault("escalated", False)


def _sidebar() -> None:
    ss = st.session_state
    with st.sidebar:
        st.markdown('<div class="sec">Conversation</div>', unsafe_allow_html=True)
        if st.button("➕ New chat", use_container_width=True):
            for k in ("messages", "pending", "queued"):
                ss[k] = [] if k == "messages" else None
            ss.session_id, ss.synced, ss.escalated = f"web-{uuid.uuid4().hex[:10]}", 0, False
            st.rerun()
        with st.expander("Demo options"):
            st.caption(f"Session `{ss.session_id}`")
            fault = st.toggle(
                "Simulate order-system outage",
                key="fault",
                help="Sends X-Fault: orders_down to test graceful failure + escalation",
            )
            if fault:
                st.caption("Order lookups will fail - watch Pip degrade gracefully.")


def _cards(cards: list[dict]) -> None:
    seen_orders: set[str] = set()
    for c in cards:
        t, d = c["type"], c["data"]
        if t == "order" and d["order_id"] not in seen_orders:
            seen_orders.add(d["order_id"])
            st.markdown(theme.order_card(d), unsafe_allow_html=True)
        elif t == "order_list":
            for o in d[:6]:
                if o["order_id"] not in seen_orders:
                    seen_orders.add(o["order_id"])
                    st.markdown(theme.order_card(o), unsafe_allow_html=True)
        elif t == "eligibility":
            st.markdown(theme.eligibility_card(d), unsafe_allow_html=True)
        elif t == "action_result":
            st.markdown(theme.result_card(d), unsafe_allow_html=True)
        elif t == "escalation":
            st.markdown(theme.handoff_card(d), unsafe_allow_html=True)
        elif t == "ticket":
            st.markdown(f'<span class="chip info">🎫 {d["ticket_id"]}</span>', unsafe_allow_html=True)


def _trace(m: dict) -> None:
    meta = m.get("meta")
    if not meta:
        return
    with st.expander("How Pip answered", expanded=False):
        fc = meta.get("fact_check") or ""
        kind = "ok" if fc == "passed" else ("bad" if fc.startswith("fallback") else "info")
        chips = [
            theme.chip(f"engine: {meta.get('engine')}", "vio"),
            theme.chip(f"{meta.get('latency_ms')} ms", "info"),
            theme.chip(f"fact-check: {fc.split(':')[0] or 'n/a'}", kind),
            theme.chip(f"mood: {meta.get('sentiment')}"),
        ]
        if meta.get("model"):
            chips.append(theme.chip(str(meta["model"]), ""))
        st.markdown("".join(chips), unsafe_allow_html=True)
        for t in meta.get("tools", []):
            st.markdown(f"{'✅' if t['ok'] else '⚠️'} `{t['tool']}` — {t['summary']}")
        if meta.get("sources"):
            st.caption("Sources: " + ", ".join(meta["sources"]))


def _message(i: int, m: dict, last: bool) -> None:
    ss = st.session_state
    avatar = "🧑" if m["role"] == "user" else ("🎧" if m.get("author") else "✨")
    with st.chat_message(m["role"], avatar=avatar):
        if m.get("author"):
            st.markdown(f'<span class="chip info">🎧 {m["author"]} · Support team</span>', unsafe_allow_html=True)
        st.markdown(m["content"])
        if m["role"] == "assistant":
            _cards(m.get("cards", []))
            p = m.get("pending")
            if p and last and ss.pending and ss.pending["action_id"] == p["action_id"]:
                st.markdown(theme.pending_card(p), unsafe_allow_html=True)
                c1, c2, _ = st.columns([1, 1, 3])
                if c1.button("✔ Confirm", type="primary", key=f"yes-{p['action_id']}", use_container_width=True):
                    ss.queued = ("Confirm", {"action_id": p["action_id"], "decision": "confirm"})
                    st.rerun()
                if c2.button("✖ Cancel", key=f"no-{p['action_id']}", use_container_width=True):
                    ss.queued = ("Cancel", {"action_id": p["action_id"], "decision": "decline"})
                    st.rerun()
            _trace(m)


def _send(text: str, action: dict | None = None) -> None:
    ss, api = st.session_state, get_api()
    ss.messages.append({"role": "user", "content": text})
    with st.chat_message("user", avatar="🧑"):
        st.markdown(text)
    payload = {
        "session_id": ss.session_id,
        "message": text,
        "customer_token": ss.token,
        "action": action,
        "fault": "orders_down" if st.session_state.get("fault") else None,
    }
    final, buffer = None, ""
    with st.chat_message("assistant", avatar="✨"):
        status = st.status("Pip is working…", expanded=True)
        out = st.empty()
        try:
            for ev in api.stream_chat(payload):
                if ev["type"] == "status":
                    status.update(label=ev["text"])
                elif ev["type"] == "tool" and ev.get("phase") == "start":
                    status.write(f"⚙️ {TOOL_LABEL.get(ev['name'], ev['name'])}…")
                elif ev["type"] == "tool" and ev.get("phase") == "done":
                    status.write(f"{'✅' if ev['ok'] else '⚠️'} {ev['name']} — {ev['summary']}")
                elif ev["type"] == "token":
                    buffer += ev["text"]
                    out.markdown(buffer + " ▌")
                elif ev["type"] == "final":
                    final = ev["response"]
                elif ev["type"] == "error":
                    raise BackendError(ev["error"])
        except BackendError as exc:
            status.update(label="Connection problem", state="error")
            api_down_banner(exc)
            ss.messages.pop()
            return
        status.update(label="Done", state="complete", expanded=False)
    if final is None:
        return
    if final.get("handoff_active"):
        ss.messages.append(
            {
                "role": "assistant",
                "author": "Support team",
                "content": "_A human agent is handling your case and will reply here._",
            }
        )
    else:
        ss.messages.append(
            {
                "role": "assistant",
                "content": final["reply"],
                "cards": final.get("cards", []),
                "pending": final.get("pending_action"),
                "meta": {
                    "engine": final["engine"],
                    "model": final.get("model"),
                    "latency_ms": final["latency_ms"],
                    "fact_check": final.get("fact_check"),
                    "sentiment": final["sentiment"],
                    "tools": final["tool_calls"],
                    "sources": final["sources"],
                },
            }
        )
    ss.pending = final.get("pending_action")
    ss.escalated = bool(final.get("escalated"))
    ss.synced = len(ss.messages)
    st.rerun()


def _poll_human() -> None:
    """While a case is escalated, pull in messages typed by the human agent."""
    ss = st.session_state
    try:
        status, hist = get_api().call("GET", f"/chat/{ss.session_id}/history")
    except BackendError:
        return
    if status != 200:
        return
    known = {m["content"] for m in ss.messages if m.get("author")}
    new = [h for h in hist if h.get("author") and h["content"] not in known]
    if new:
        for h in new:
            ss.messages.append({"role": "assistant", "author": h["author"], "content": h["content"]})
        st.rerun()


def render() -> None:
    """Chat page."""
    _init()
    ss = st.session_state
    _sidebar()
    st.markdown(
        theme.hero(
            "Hi, I'm Pip",
            "QuickCart's AI support assistant - orders, returns, delivery and policies, with a human always one step away.",
        ),
        unsafe_allow_html=True,
    )
    if not ss.messages:
        st.markdown('<div class="sec">Try one of these</div>', unsafe_allow_html=True)
        cols = st.columns(len(SUGGESTIONS))
        for col, (label, prompt) in zip(cols, SUGGESTIONS, strict=True):
            if col.button(label, use_container_width=True, key=f"sg-{label}"):
                ss.queued = (prompt, None)
                st.rerun()
        st.markdown(
            '<p class="hint">Tip: sign in (from the sidebar) to unlock order history, cancellations, '
            "address changes and returns - every change asks for your confirmation first.</p>",
            unsafe_allow_html=True,
        )
    for i, m in enumerate(ss.messages):
        _message(i, m, last=i == len(ss.messages) - 1)
    if ss.escalated:
        st.fragment(run_every=4)(_poll_human)()
    typed = st.chat_input("Ask about an order, a return, or a policy…")
    if typed:
        ss.queued = (typed, None)
    if ss.queued:
        text, action = ss.queued
        ss.queued = None
        _send(text, action)
