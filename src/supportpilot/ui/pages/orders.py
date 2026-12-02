"""My orders: the signed-in customer's history with live status cards."""

import streamlit as st

from supportpilot.ui import theme
from supportpilot.ui.common import BackendError, api_down_banner, get_api


def render() -> None:
    """Order-history page (requires a signed-in customer)."""
    st.markdown(
        theme.hero("My orders", "Everything you've ordered from QuickCart, with live delivery status.", "📦"),
        unsafe_allow_html=True,
    )
    token = st.session_state.get("token")
    if not token:
        st.info("You're browsing as a guest. Use **Sign in** in the sidebar to see your orders.")
        return
    try:
        status, orders = get_api().call("GET", "/v1/me/orders", token=token)
    except BackendError as exc:
        api_down_banner(exc)
        return
    if status != 200:
        st.warning("Your session expired - please sign in again.")
        st.session_state.token = st.session_state.customer = None
        st.rerun()
        return
    spend = sum(o["total_amount"] for o in orders if o["status"] != "cancelled")
    transit = sum(1 for o in orders if o["status"] in ("placed", "shipped", "delayed"))
    c1, c2, c3 = st.columns(3)
    c1.markdown(theme.kpi(len(orders), "Orders"), unsafe_allow_html=True)
    c2.markdown(theme.kpi(transit, "In progress"), unsafe_allow_html=True)
    c3.markdown(theme.kpi(theme.money(spend), "Total spend"), unsafe_allow_html=True)
    flt = st.pills("Filter", ["all", *theme.STATUS], default="all", format_func=lambda s: s.replace("_", " ").title())
    left, right = st.columns(2)
    shown = [o for o in orders if flt in (None, "all") or o["status"] == flt]
    for i, o in enumerate(shown):
        with (left, right)[i % 2]:
            st.markdown(theme.order_card(o), unsafe_allow_html=True)
            if st.button("Ask Pip about this order", key=f"ask-{o['order_id']}", use_container_width=True):
                st.session_state.queued = (f"Tell me about {o['order_id']}", None)
                st.info("Open the chat page and ask Pip - your order is in the history.")
    if not shown:
        st.caption("No orders match this filter.")
