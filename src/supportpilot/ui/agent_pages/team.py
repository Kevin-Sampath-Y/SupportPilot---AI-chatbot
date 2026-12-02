"""Team: supervisor-only view of staff accounts and workload."""

import streamlit as st

from supportpilot.ui import theme
from supportpilot.ui.common import BackendError, agent_call, api_down_banner


def render() -> None:
    """Staff list + who is handling what. The API enforces the supervisor role, not just this menu."""
    st.markdown(
        theme.hero("Team", "Staff accounts and current workload (supervisors only).", "👥"), unsafe_allow_html=True
    )
    try:
        status, team = agent_call("GET", "/v1/agents")
        _, escs = agent_call("GET", "/v1/console/escalations")
    except BackendError as exc:
        api_down_banner(exc)
        return
    if status != 200:
        st.error("Only supervisors can view the team.")
        return
    load: dict[str, int] = {}
    for e in escs:
        if e["status"] != "resolved" and e.get("assigned_to"):
            load[e["assigned_to"]] = load.get(e["assigned_to"], 0) + 1
    cols = st.columns(max(len(team), 1))
    for col, a in zip(cols, team, strict=False):
        col.markdown(
            theme.kpi(load.get(a["display_name"], 0), f"{a['display_name']} · active chats"), unsafe_allow_html=True
        )
    st.markdown('<div class="sec">Accounts</div>', unsafe_allow_html=True)
    st.dataframe(
        [
            {
                "Name": a["display_name"],
                "Username": a["username"],
                "Role": a["role"],
                "Active": a["active"],
                "Locked": a["locked"],
                "Last sign-in": (a["last_login_at"] or "never")[:19].replace("T", " "),
            }
            for a in team
        ],
        use_container_width=True,
        hide_index=True,
    )
    unassigned = sum(1 for e in escs if e["status"] == "pending")
    st.caption(f"{unassigned} escalation(s) waiting for someone to take them.")
