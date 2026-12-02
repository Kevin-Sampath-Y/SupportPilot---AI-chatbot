"""System page: health, configuration, guardrail matrix and the latest evaluation results."""

import csv
from pathlib import Path

import streamlit as st

from supportpilot.brain.llm import gemini_models, mode
from supportpilot.config import get_settings
from supportpilot.ui import theme
from supportpilot.ui.common import health

ROOT = Path(__file__).resolve().parents[4]

GUARDRAILS = [
    (
        "Prompt-injection screen",
        "Known attack patterns are blocked before the model sees them; customer text is wrapped as untrusted data.",
    ),
    (
        "Server-side access control",
        "Identity comes from a signed one-time-code token. The model can't choose whose data a tool touches.",
    ),
    (
        "Guest limits",
        "Guests need order id + the email they typed; wrong email and unknown order give the same answer (no enumeration).",
    ),
    (
        "Confirm-then-act",
        "Cancel, address change and returns are prepared by the model but executed by deterministic code after you press Confirm.",
    ),
    ("Policy engine", "Return window, delivery state and refund thresholds are decided by code, never by the LLM."),
    (
        "Fact checker",
        "Every reply is checked against tool results: order ids, amounts, day-counts and 'it's done' claims. One repair, then a safe fallback.",
    ),
    ("Privacy redaction", "Foreign emails are masked in replies, logs and hand-off summaries."),
    (
        "Human in the loop",
        "High-value refunds need a human; angry, sensitive or repeated-failure chats escalate; agents can take over the chat.",
    ),
    (
        "Graceful degradation",
        "Gemini outage → model fallback chain → offline demo brain. Order-system outage → honest message + escalation.",
    ),
]


def render() -> None:
    """System overview page."""
    st.markdown(
        theme.hero("System", "Health, configuration, guardrails and evaluation at a glance.", "⚙️"),
        unsafe_allow_html=True,
    )
    h, s = health(), get_settings()
    c1, c2, c3, c4 = st.columns(4)
    c1.markdown(theme.kpi("online" if h else "offline", "API"), unsafe_allow_html=True)
    c2.markdown(theme.kpi((h or {}).get("database", {}).get("backend", "-"), "Database"), unsafe_allow_html=True)
    c3.markdown(theme.kpi(mode(), "Engine"), unsafe_allow_html=True)
    c4.markdown(theme.kpi(s.APP_ENV, "Environment"), unsafe_allow_html=True)
    if h:
        st.caption(f"Database server: {h['database'].get('version', '')} · API v{h['version']}")
    st.markdown('<div class="sec">Model chain</div>', unsafe_allow_html=True)
    st.markdown(
        " → ".join(theme.chip(m, "ok" if mode() == "gemini" else "") for m in gemini_models())
        + theme.chip("offline demo brain", "warn"),
        unsafe_allow_html=True,
    )
    st.markdown('<div class="sec">Guardrails</div>', unsafe_allow_html=True)
    left, right = st.columns(2)
    for i, (name, text) in enumerate(GUARDRAILS):
        with (left, right)[i % 2]:
            st.markdown(
                f'<div class="card"><b>🛡 {name}</b><div class="hint" style="margin-top:4px">{text}</div></div>',
                unsafe_allow_html=True,
            )
    results = ROOT / "reports" / "eval_results.csv"
    if results.exists():
        st.markdown('<div class="sec">Latest evaluation</div>', unsafe_allow_html=True)
        with results.open(encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        st.dataframe(rows, use_container_width=True, hide_index=True)
    arch = ROOT / "docs" / "architecture.png"
    if arch.exists():
        st.markdown('<div class="sec">Architecture</div>', unsafe_allow_html=True)
        st.image(str(arch))
