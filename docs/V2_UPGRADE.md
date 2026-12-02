# SupportPilot v2 - what changed and why

## 1. Agent: LLM-first with deterministic guard-rails
`src/supportpilot/brain/` implements a LangGraph cycle: **prepare → llm_step ⇄ tool_step → verify → (repair) → finish**.
* The model (Gemini via `bind_tools`) decides which of **8 tools** to call - `lookup_order`, `list_my_orders`, `search_knowledge_base`,
  `check_return_eligibility`, `propose_action`, `create_support_ticket`, `get_ticket_status`, `escalate_to_human` - and may call several per step
  (parallel calls = multi-order questions). Loop bound: `LLM_MAX_STEPS` (6).
* **Memory**: the durable dialogue (LangGraph checkpointer; Postgres when `DATABASE_URL` is Postgres), a rolling summary of old turns, working memory
  of orders discussed and emails typed, and - when signed in - the customer's order history injected into every prompt.
* **Clarifying questions** are prompt policy plus tool results (`reason_required`, `address_incomplete`, ambiguous order → list candidates).
* Model chain: `GEMINI_MODEL` → `GEMINI_FALLBACK_MODELS` → offline demo brain. (v1's default `gemini-2.5-flash` is legacy; v2 defaults to `gemini-3.8-flash`.)
* The **offline demo brain** (`brain/demo_model.py`) speaks the same tool-calling protocol with keyword planning, so the whole product runs without a key and tests are reproducible.

## 2. Guard-rails (where each one lives)
| Risk | Guard | File |
|---|---|---|
| Prompt injection | pattern screen before the model; user text treated as data | `brain/nodes.py`, `agent/guardrails.py` |
| Acting for someone else | identity from signed token only; guest email must have been typed by the customer; other customers' orders look "not found" | `brain/tools.py`, `api/routers/customers.py` |
| Unwanted changes | `propose_action` only prepares; executed by `brain/actions.py` after Confirm; token + customer id re-checked | `brain/actions.py` |
| Policy bending | return window / state / duplicate / $100 threshold in code | `db/repository.py::return_eligibility` |
| Hallucinated facts | ids, amounts, day-counts and "it's done" claims checked against tool results; one repair, then safe composer | `brain/factcheck.py`, `brain/composer.py` |
| Data leakage | email redaction in replies, logs, hand-offs | `agent/guardrails.py` |
| Bot stuck / angry user | deterministic escalation (human asked, angry ×1 or negative ×2, sensitive topics, KB fails ×2, tools fail ×2) | `brain/nodes.py::verify` |
| LLM outage | fallback chain → demo brain, flagged in UI | `brain/llm.py`, `brain/nodes.py::llm_step` |

## 3. Human in the loop
Refunds above $100 become `pending_approval` → **agent app → Approvals**. Escalations carry a masked, structured hand-off summary; an agent can
**take over** (`in_progress`) and reply into the customer's chat - the bot then stays silent until resolved.

## 4. Data layer
SQLAlchemy 2 + psycopg 3. `normalise_url()` accepts Neon's `postgresql://…?sslmode=require`; `pool_pre_ping` + `pool_recycle` survive Neon's scale-to-zero;
IDs come from a `counters` table (`UPDATE … RETURNING`) so parallel workers never collide (tested with 20 parallel inserts). New tables: `counters`, `otp_codes`,
`chat_messages`, `return_requests`; `orders.shipping_address`. `scripts/verify_database.py` checks any backend.

## 5. Retrieval
Offline hashing index (calibrated gate) **plus**, when a key is present, a Gemini-embedding collection; results are fused by reciprocal-rank fusion. Any semantic
failure silently falls back to the offline index. Semantic threshold `MIN_SEMANTIC_SCORE=0.65` is a default that could not be calibrated here (no key).

## 6. UI
Streamlit multi-page app, custom dark theme/CSS: streaming status + validated reply, order cards with timelines, eligibility/ticket/hand-off cards, confirm buttons,
OTP sign-in with demo inbox, "How Pip answered" trace, My orders, System page (agent app) (guardrails, evaluation).

## 7. API additions
`/chat/stream` (SSE), `/v1/auth/otp/*`, `/v1/me/orders…` (+cancel/address/return/eligibility), `/v1/returns` (+decision), `/v1/console/*`, `PATCH /v1/tickets|escalations/{id}`,
`GET /v1/escalations/{id}`, console reply endpoint.


## v2.1: customer / agent split
Two separate Streamlit apps (customer :8501, agent :8502) on one FastAPI backend, replacing the single page that showed both. Staff log in with their own accounts (roles `agent` and `supervisor`; scrypt hashes; lock-out; signed `X-Agent-Token`). Console routes require both the service key and an agent token; approvals, takeovers and replies are attributed from the token, not request bodies. The agent Inbox is a live two-pane view (3-4 s refresh) of the same chat the customer sees. No voice/call feature was added, by design.
