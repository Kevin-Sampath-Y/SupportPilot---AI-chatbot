"""Approvals: high-value refunds that need a human decision."""

import streamlit as st

from supportpilot.ui import theme
from supportpilot.ui.common import BackendError, agent_call, api_down_banner


def _decide(return_id: str, approve: bool, note: str) -> None:
    agent_call("POST", f"/v1/returns/{return_id}/decision", json={"approve": approve, "note": note})
    st.rerun()


def render() -> None:
    """Approve or reject pending returns; decisions are attributed to the signed-in agent."""
    st.markdown(
        theme.hero("Approvals", "Refunds above the auto-approval limit wait here for a human.", "✅"),
        unsafe_allow_html=True,
    )
    try:
        _, pending = agent_call("GET", "/v1/returns", params={"status": "pending_approval"})
        _, allr = agent_call("GET", "/v1/returns")
    except BackendError as exc:
        api_down_banner(exc)
        return
    st.markdown(f'<div class="sec">Awaiting a decision ({len(pending)})</div>', unsafe_allow_html=True)
    if not pending:
        st.success("Nothing waiting. Refunds above $100 will appear here.")
    for r in pending:
        with st.container(border=True):
            a, b = st.columns([3, 2])
            a.markdown(
                f"**{r['return_id']}** · order **{r['order_id']}** · refund **{theme.money(r['refund_amount'])}**"
            )
            a.caption(f"Reason given: {r['reason']}")
            note = b.text_input("Note (optional)", key=f"note-{r['return_id']}")
            ok, no = b.columns(2)
            if ok.button("Approve", type="primary", key=f"ap-{r['return_id']}", use_container_width=True):
                _decide(r["return_id"], True, note)
            if no.button("Reject", key=f"rj-{r['return_id']}", use_container_width=True):
                _decide(r["return_id"], False, note)
    done = [r for r in allr if r["status"] != "pending_approval"]
    if done:
        st.markdown('<div class="sec">Decided</div>', unsafe_allow_html=True)
        st.dataframe(
            [
                {
                    k: r.get(k)
                    for k in ("return_id", "order_id", "refund_amount", "status", "decided_by", "decision_note")
                }
                for r in done
            ],
            use_container_width=True,
            hide_index=True,
        )
