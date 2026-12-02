# ✦ SupportPilot v2 - LLM-first customer-support agent

An AI support agent for the fictional retailer **QuickCart** that behaves like a real product: it calls tools, remembers the
conversation and the customer's order history, handles several orders and intents in one message, asks clarifying questions,
asks before it changes anything, and hands over to a human when it should. **Synthetic data only.**

**Stack:** Python 3.11+ · LangGraph (tool-calling agent) · Gemini (optional, free tier) · FastAPI · **Neon Postgres** (SQLite offline) ·
Chroma (hybrid retrieval) · Streamlit (multi-page UI) · pytest + ruff.

![chat](docs/evidence/v21-03-customer-chat-handoff.png)

## What's new in v2 (vs. v1)
| v1 weakness | v2 answer |
|---|---|
| Intent rules decide everything | **LLM-first**: Gemini chooses among 8 tools in a bounded loop; rules only guard (injection, policy, escalation) |
| One order per question, no real memory | Multi-order + multi-intent in one turn; rolling **conversation memory** + signed-in **order history** in context |
| Guessed when unsure | **Clarifying questions** (which order? what reason? full address?) |
| Read-only | **Self-service actions** - cancel, change address, return - always **confirm-then-act** |
| Email text = identity | **One-time-code login** (hashed, expiring, attempt-limited, no account enumeration) |
| Bot-only | **Human in the loop**: high-value refunds need approval; escalations; agents take over the chat from a **separate agent workspace with its own login** |
| Bland UI | Dark, vibrant two-app UI (customer chat and staff workspace): streaming, order cards + timelines, confirm buttons, live agent inbox, system page |
| SQLite only | **Neon (serverless Postgres)** via SQLAlchemy + psycopg 3; conversation memory also in Postgres |
| LLM could say anything | Deterministic **fact checker** on every reply (+1 repair, then a safe fallback composer) |

Details: [docs/V2_UPGRADE.md](docs/V2_UPGRADE.md) · architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) ·
guardrails: [docs/PRIVACY_AND_SAFETY.md](docs/PRIVACY_AND_SAFETY.md) · honest limits: [docs/VERIFICATION_AND_LIMITATIONS.md](docs/VERIFICATION_AND_LIMITATIONS.md)

## Run it (Windows PowerShell / VS Code - full walkthrough in [docs/RUN_GUIDE_WINDOWS.md](docs/RUN_GUIDE_WINDOWS.md))
```powershell
python -m venv .venv ; .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt ; pip install -e .
Copy-Item .env.example .env
python scripts/run_all.py                      # seed, ingest, lint, 266 tests, 15 + 15 scenarios
python scripts/run_demo.py                      # API :8000 + customer app :8501 + agent app :8502 (Ctrl+C stops all)
# or by hand, three terminals:
uvicorn supportpilot.api.main:app --port 8000
streamlit run src/supportpilot/ui/customer_app.py --server.port 8501   # customers
streamlit run src/supportpilot/ui/agent_app.py --server.port 8502      # support agents
# customer chat  -> http://localhost:8501     agent workspace -> http://localhost:8502
```
Works **without any key** (offline demo brain). To use Gemini add `GEMINI_API_KEY=` to `.env` (never commit it).
To use Neon, follow [docs/NEON_SETUP.md](docs/NEON_SETUP.md) and run `python scripts/verify_database.py`.

## Engines (`LLM_MODE` in `.env`)
`auto` (default): Gemini when a key is set, else the offline demo brain · `demo`: offline brain · `on`: Gemini · `off`: the original v1 rules engine
(kept so the 15 spec scenarios still pass). Gemini failure → model fallback chain → demo brain; the UI shows which engine answered.

## Try these
Guest: *"Where are QC-10001 and QC-10002? asha.rao@example.com"* · *"Where is QC-10001 and also what's your return window?"*
Signed in (customer login page, demo account Asha Rao): *"show my orders"* · *"cancel my order"* (clarifies) · *"return QC-10010, the headphones are too tight"* → confirm →
open the **agent app** (login `priya` / `QuickCart!2026`; `dana` is a supervisor) → Approvals → approve · *"I want to talk to a human"* → Inbox → take over and reply; the reply shows in the customer's chat and the customer's answer shows in the inbox.

## Two apps, one backend
The customer app (8501) and the agent workspace (8502) are separate Streamlit apps with separate sign-ins and sessions; they only talk through the FastAPI API and the database, exactly like a real support desk. Agents sign in with a username and password (scrypt-hashed, lock-out after 5 failures); the API issues a signed staff token and attributes every approval, takeover and reply to the signed-in agent. Customer tokens cannot open staff routes and vice versa.

## Tests & evaluation
`pytest` (266 tests, incl. real-Postgres run), `scripts/run_eval.py` (15 spec scenarios), `scripts/run_eval_v2.py` (15 multi-turn scenarios; `--mode live` grades Gemini).
Reports in `reports/`. Screenshots in `docs/evidence/`.
