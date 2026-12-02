"""Visual identity: CSS and small HTML component builders (all dynamic text is HTML-escaped)."""

from datetime import date, datetime
from html import escape

STATUS = {
    "placed": ("Placed", "#38BDF8"),
    "shipped": ("Shipped", "#8B5CF6"),
    "delivered": ("Delivered", "#22C55E"),
    "delayed": ("Delayed", "#F59E0B"),
    "cancelled": ("Cancelled", "#94A3B8"),
    "refund_pending": ("Refund pending", "#EC4899"),
}

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
:root{--bg:#0A0F1F;--panel:#111833;--panel2:#161F44;--line:rgba(139,92,246,.28);--txt:#E6EAFF;--mut:#9AA6D6;
--v:#8B5CF6;--c:#22D3EE;--p:#EC4899;--g:#22C55E;--a:#F59E0B}
html,body,[class*="css"],.stApp{font-family:'Inter',system-ui,sans-serif}
.stApp{background:radial-gradient(1200px 600px at 85% -10%,rgba(139,92,246,.22),transparent 60%),
radial-gradient(900px 500px at -10% 10%,rgba(34,211,238,.14),transparent 55%),var(--bg)}
header[data-testid="stHeader"]{background:transparent}
.block-container{padding-top:1.2rem;max-width:1100px}
section[data-testid="stSidebar"]{background:linear-gradient(180deg,#0E1530 0%,#0A0F1F 100%);border-right:1px solid var(--line)}
section[data-testid="stSidebar"] .block-container{padding-top:1rem}
/* hero */
.hero{position:relative;overflow:hidden;border-radius:22px;padding:22px 26px;margin-bottom:14px;border:1px solid var(--line);
background:linear-gradient(120deg,rgba(139,92,246,.35),rgba(34,211,238,.18) 55%,rgba(236,72,153,.22));}
.hero:after{content:"";position:absolute;right:-60px;top:-60px;width:220px;height:220px;border-radius:50%;
background:radial-gradient(circle,rgba(255,255,255,.18),transparent 65%)}
.hero h1{margin:0;font-size:1.7rem;font-weight:800;letter-spacing:-.02em;color:#fff}
.hero p{margin:.25rem 0 0;color:#D5DBFF;font-size:.95rem}
.hero .logo{display:inline-flex;align-items:center;justify-content:center;width:44px;height:44px;border-radius:14px;margin-right:12px;
background:linear-gradient(135deg,var(--v),var(--c));box-shadow:0 8px 24px rgba(139,92,246,.5);font-size:1.4rem;vertical-align:middle}
/* chips & pills */
.pill{display:inline-block;padding:3px 11px;border-radius:999px;font-size:.74rem;font-weight:700;letter-spacing:.02em;
border:1px solid currentColor;background:color-mix(in srgb,currentColor 14%,transparent)}
.chip{display:inline-flex;align-items:center;gap:6px;padding:4px 12px;border-radius:999px;font-size:.76rem;font-weight:600;margin:2px 6px 2px 0;
background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.12);color:var(--txt)}
.chip.ok{color:#86EFAC;border-color:rgba(34,197,94,.45);background:rgba(34,197,94,.1)}
.chip.warn{color:#FCD34D;border-color:rgba(245,158,11,.45);background:rgba(245,158,11,.1)}
.chip.bad{color:#FCA5A5;border-color:rgba(239,68,68,.45);background:rgba(239,68,68,.1)}
.chip.info{color:#A5F3FC;border-color:rgba(34,211,238,.45);background:rgba(34,211,238,.1)}
.chip.vio{color:#DDD6FE;border-color:rgba(139,92,246,.55);background:rgba(139,92,246,.14)}
.dot{width:8px;height:8px;border-radius:50%;background:currentColor;box-shadow:0 0 10px currentColor;display:inline-block}
/* cards */
.card{border-radius:16px;padding:14px 16px;margin:8px 0;border:1px solid var(--line);
background:linear-gradient(180deg,rgba(22,31,68,.92),rgba(17,24,51,.92));box-shadow:0 10px 30px rgba(0,0,0,.28)}
.card:hover{border-color:rgba(139,92,246,.6)}
.oc-h{display:flex;justify-content:space-between;align-items:center;margin-bottom:8px}
.oc-id{font-weight:800;font-size:1.02rem;letter-spacing:.01em}
.oc-items{color:var(--mut);font-size:.88rem;margin:8px 0 6px}
.oc-f{display:flex;flex-wrap:wrap;gap:8px 18px;font-size:.84rem;color:var(--txt)}
.oc-f b{color:#fff}.mut{color:var(--mut)}
.tl{display:flex;align-items:center;margin:10px 2px 4px}
.tl .s{display:flex;flex-direction:column;align-items:center;min-width:64px;font-size:.68rem;color:var(--mut)}
.tl .n{width:14px;height:14px;border-radius:50%;background:#2A3563;border:2px solid #2A3563;margin-bottom:4px}
.tl .s.on .n{background:var(--col);border-color:var(--col);box-shadow:0 0 12px var(--col)}
.tl .s.on{color:#fff}
.tl .l{flex:1;height:3px;background:#2A3563;margin:0 -8px 16px;border-radius:3px}
.tl .l.on{background:linear-gradient(90deg,var(--col),var(--col))}
.pend{border:1px solid rgba(245,158,11,.55);background:linear-gradient(120deg,rgba(245,158,11,.14),rgba(236,72,153,.1))}
.pend h4{margin:0 0 4px;color:#FCD34D;font-size:.9rem}
.ok-card{border-color:rgba(34,197,94,.5);background:linear-gradient(120deg,rgba(34,197,94,.14),rgba(34,211,238,.08))}
.kpi{border-radius:16px;padding:14px 16px;border:1px solid var(--line);background:linear-gradient(135deg,rgba(139,92,246,.2),rgba(17,24,51,.9))}
.kpi .v{font-size:1.9rem;font-weight:800;line-height:1.1;background:linear-gradient(90deg,#fff,#C4B5FD);-webkit-background-clip:text;-webkit-text-fill-color:transparent}
.kpi .k{color:var(--mut);font-size:.78rem;text-transform:uppercase;letter-spacing:.08em;font-weight:600}
.mail{border-radius:14px;padding:12px 14px;border:1px dashed rgba(34,211,238,.6);background:rgba(34,211,238,.07);font-size:.82rem}
.mail .code{font-size:1.5rem;font-weight:800;letter-spacing:.35em;color:#A5F3FC;margin-top:4px}
.sec{font-size:.72rem;text-transform:uppercase;letter-spacing:.12em;color:var(--mut);font-weight:700;margin:16px 0 6px}
.hint{color:var(--mut);font-size:.8rem}
/* chat */
[data-testid="stChatMessage"]{border-radius:18px;padding:12px 16px;margin-bottom:10px;border:1px solid rgba(255,255,255,.06);
background:rgba(17,24,51,.72);backdrop-filter:blur(6px)}
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]){background:linear-gradient(120deg,rgba(139,92,246,.42),rgba(236,72,153,.28));
border-color:rgba(139,92,246,.5)}
[data-testid="stChatMessage"] p{line-height:1.55}
[data-testid="stChatInput"]{border-radius:18px}
[data-testid="stChatInput"] textarea{font-size:.98rem}
.stChatInput>div{border:1px solid var(--line)!important;border-radius:18px!important;background:var(--panel)!important}
/* buttons */
.stButton>button,.stFormSubmitButton>button{border-radius:12px;border:1px solid var(--line);font-weight:600;transition:all .15s ease;
background:linear-gradient(180deg,#1A2350,#131B3E);color:var(--txt)}
.stButton>button:hover,.stFormSubmitButton>button:hover{border-color:var(--v);transform:translateY(-1px);box-shadow:0 8px 22px rgba(139,92,246,.35)}
.stButton>button[kind="primary"],.stFormSubmitButton>button[kind="primary"]{background:linear-gradient(120deg,var(--v),#6D5BFF 50%,var(--c));border:none;color:#fff}
.typing span{display:inline-block;width:7px;height:7px;margin:0 2px;border-radius:50%;background:var(--v);animation:b 1.2s infinite}
.typing span:nth-child(2){animation-delay:.15s}.typing span:nth-child(3){animation-delay:.3s}
@keyframes b{0%,80%,100%{transform:scale(.6);opacity:.5}40%{transform:scale(1);opacity:1}}
.stTabs [data-baseweb="tab"]{font-weight:600}
div[data-testid="stExpander"]{border-radius:14px;border:1px solid var(--line);background:rgba(17,24,51,.6)}
a{color:#A5B4FC}
</style>
"""


def money(value: float) -> str:
    """$1,234.50"""
    return f"${float(value):,.2f}"


def fdate(value: object) -> str:
    """'25 Nov' for dates / ISO strings; '-' when unknown."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value).date()
        except ValueError:
            return escape(value)
    if isinstance(value, datetime):
        value = value.date()
    return value.strftime("%d %b") if isinstance(value, date) else "-"


def pill(status: str) -> str:
    """Coloured order-status pill."""
    label, colour = STATUS.get(status, (status.replace("_", " ").title(), "#94A3B8"))
    return f'<span class="pill" style="color:{colour}">{escape(label)}</span>'


def chip(text: str, kind: str = "") -> str:
    """Small rounded label."""
    return f'<span class="chip {kind}">{escape(text)}</span>'


def hero(title: str, subtitle: str, icon: str = "✦") -> str:
    """Page header block."""
    return f'<div class="hero"><h1><span class="logo">{icon}</span>{escape(title)}</h1><p>{escape(subtitle)}</p></div>'


def kpi(value: object, label: str) -> str:
    """Big-number tile."""
    return f'<div class="kpi"><div class="v">{escape(str(value))}</div><div class="k">{escape(label)}</div></div>'


def timeline(order: dict) -> str:
    """Placed -> Shipped -> Delivered progress strip (cancelled orders show a single terminal step)."""
    status = order["status"]
    colour = STATUS.get(status, ("", "#8B5CF6"))[1]
    if status == "cancelled":
        steps = [("Placed", True), ("Cancelled", True)]
    else:
        reached = {"placed": 1, "shipped": 2, "delayed": 2, "delivered": 3, "refund_pending": 3}.get(status, 1)
        label2 = "Delayed" if status == "delayed" else "Shipped"
        steps = [("Placed", reached >= 1), (label2, reached >= 2), ("Delivered", reached >= 3)]
    out = []
    for i, (name, on) in enumerate(steps):
        if i:
            out.append(f'<div class="l {"on" if on else ""}"></div>')
        out.append(f'<div class="s {"on" if on else ""}"><div class="n"></div>{name}</div>')
    return f'<div class="tl" style="--col:{colour}">{"".join(out)}</div>'


def order_card(o: dict) -> str:
    """Rich order card: id, status pill, timeline, items, totals, carrier/ETA."""
    items = ", ".join(
        f"{i.get('quantity', i.get('qty', 1))} × {escape(i.get('product_name', i.get('product', '')))}"
        for i in o.get("items", [])
    )
    bits = [f"<span><b>{money(o['total_amount'])}</b></span>"]
    if o.get("carrier"):
        bits.append(f'<span class="mut">{escape(o["carrier"])} · {escape(o.get("tracking_number") or "")}</span>')
    if o.get("delivered_date"):
        bits.append(f"<span>Delivered <b>{fdate(o['delivered_date'])}</b></span>")
    elif o.get("expected_delivery_date") and o["status"] not in ("cancelled",):
        bits.append(f"<span>ETA <b>{fdate(o['expected_delivery_date'])}</b></span>")
    if o.get("delay_reason"):
        bits.append(f'<span style="color:#FCD34D">⚠ {escape(o["delay_reason"])}</span>')
    if o.get("return_status"):
        bits.append(f'<span class="chip vio">Return: {escape(o["return_status"].replace("_", " "))}</span>')
    addr = f'<div class="hint">📍 {escape(o["shipping_address"])}</div>' if o.get("shipping_address") else ""
    return (
        f'<div class="card"><div class="oc-h"><span class="oc-id">{escape(o["order_id"])}</span>{pill(o["status"])}</div>'
        f'{timeline(o)}<div class="oc-items">{items}</div><div class="oc-f">{"".join(bits)}</div>{addr}</div>'
    )


def eligibility_card(e: dict) -> str:
    """Return-policy verdict card."""
    if e["eligible"]:
        extra = "Human review required" if e["needs_human_approval"] else "Auto-approval"
        body = (
            f'<span class="chip ok">Eligible</span><span class="chip info">{e["days_left"]} days left</span>'
            f'<span class="chip warn">{extra}</span> <b>{money(e["refund_amount"])}</b> refund'
        )
    else:
        reason = e["reason_code"].replace("_", " ")
        body = f'<span class="chip bad">Not eligible</span><span class="chip">{escape(reason)}</span>'
    return f'<div class="card"><div class="oc-h"><span class="oc-id">Return check · {escape(e["order_id"])}</span></div>{body}</div>'


def pending_card(p: dict) -> str:
    """Confirm-before-acting banner (the buttons are Streamlit widgets rendered below it)."""
    human = '<span class="chip warn">Needs human approval</span>' if p.get("needs_human_approval") else ""
    return f'<div class="card pend"><h4>Waiting for your confirmation</h4>{escape(p["summary"])}<div style="margin-top:6px">{human}</div></div>'


def result_card(r: dict) -> str:
    """Executed-action outcome."""
    ok = r.get("ok")
    label = {
        "cancel_order": "Order cancelled",
        "change_address": "Address updated",
        "return_order": "Return submitted",
    }.get(r.get("kind", ""), "Done")
    extra = f" · {escape(r['return_id'])}" if r.get("return_id") else ""
    cls, icon = ("ok-card", "✔") if ok else ("pend", "✖")
    return f'<div class="card {cls}"><b>{icon} {escape(label if ok else "Action not completed")}</b>{extra} · {escape(r.get("order_id", ""))}</div>'


def handoff_card(e: dict) -> str:
    """Escalation reference card."""
    t = f" · ticket {escape(e['ticket_id'])}" if e.get("ticket_id") else ""
    return (
        f'<div class="card" style="border-color:rgba(34,211,238,.55)"><b>👩‍💻 Human agent notified</b> '
        f'<span class="chip info">{escape(e["escalation_id"])}</span><span class="hint">{t}</span></div>'
    )


def mail_card(email: str, code: str | None) -> str:
    """Simulated inbox message with the one-time code."""
    shown = escape(code) if code else "······"
    return (
        f'<div class="mail">📧 <b>To:</b> {escape(email)}<br><span class="hint">Demo inbox - in production this is emailed.</span>'
        f'<div class="code">{shown}</div></div>'
    )


# Staff workspace: same family, cooler "work tool" accent (cyan/teal instead of violet) so the two apps are never confused.
AGENT_CSS = """
<style>
:root{--v:#14B8A6;--c:#38BDF8;--line:rgba(56,189,248,.26)}
.stApp{background:radial-gradient(1100px 560px at 90% -10%,rgba(20,184,166,.20),transparent 60%),
radial-gradient(900px 500px at -10% 10%,rgba(56,189,248,.12),transparent 55%),var(--bg)}
.block-container{max-width:1400px}
.hero{background:linear-gradient(120deg,rgba(20,184,166,.32),rgba(56,189,248,.16) 55%,rgba(99,102,241,.2))}
.hero .logo{background:linear-gradient(135deg,#14B8A6,#38BDF8);box-shadow:0 8px 24px rgba(20,184,166,.45)}
.kpi{background:linear-gradient(135deg,rgba(20,184,166,.18),rgba(17,24,51,.9))}
.kpi .v{background:linear-gradient(90deg,#fff,#99F6E4);-webkit-background-clip:text;-webkit-text-fill-color:transparent}
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]){background:linear-gradient(120deg,rgba(20,184,166,.42),rgba(56,189,248,.28));
border-color:rgba(20,184,166,.55)}
.stButton>button[kind="primary"],.stFormSubmitButton>button[kind="primary"]{background:linear-gradient(120deg,#14B8A6,#0EA5E9);border:none;color:#fff}
.stButton>button:hover,.stFormSubmitButton>button:hover{border-color:#14B8A6;box-shadow:0 8px 22px rgba(20,184,166,.35)}
.thread{max-height:520px;overflow:auto}
.waiting{color:#FCD34D;border-color:rgba(245,158,11,.5);background:rgba(245,158,11,.12)}
.live{color:#86EFAC}.live .dot{animation:b 1.6s infinite}
.staffbadge{display:inline-block;padding:2px 10px;border-radius:8px;font-size:.7rem;font-weight:800;letter-spacing:.12em;
text-transform:uppercase;background:rgba(20,184,166,.18);color:#99F6E4;border:1px solid rgba(20,184,166,.5)}
</style>
"""


def agent_card(a: dict) -> str:
    """Signed-in staff card for the sidebar."""
    return (
        f'<div class="card ok-card"><b>{escape(a["display_name"])}</b><br>'
        f'<span class="hint">@{escape(a["username"])}</span> <span class="staffbadge">{escape(a["role"])}</span></div>'
    )


def customer_card(c: dict) -> str:
    """Signed-in customer card for the sidebar."""
    return (
        f'<div class="card ok-card"><b>✔ Signed in</b><br>{escape(c["customer_name"])}<br>'
        f'<span class="hint">{escape(c["email"])}</span></div>'
    )
