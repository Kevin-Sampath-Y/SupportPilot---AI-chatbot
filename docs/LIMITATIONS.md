# Limitations, deviations and scope reductions

## A. Deviations from the build spec (each is minimal and tested)

| # | Spec said | What was done | Why |
|---|---|---|---|
| D1 | `MIN_RETRIEVAL_SCORE` default 0.12 | Default 0.20 in `config.py` and `.env.example` | Calibration at 0.12 wrongly grounded "who won the football match" and "can you recommend a good movie" (spec 8.4 explicitly allows adjusting). Final table: `reports/calibration.md` |
| D2 | Retrieval = Chroma top-k by cosine; FAQ-over-policy substitution in `handle_faq` | Chroma pool of 12, then a deterministic lexical rerank (cosine + 0.5 x Jaccard of stemmed tokens against the FAQ question / policy heading, +0.3 for chunks stating "days" when the question is when / how long / how many days). Answer = the reranked top hit; sources = `[FAQ id, related policy]` for an FAQ or `[policy id]` for a policy chunk. The grounding gate still needs best cosine >= threshold AND lexical overlap with the final top hit | Cosine alone ranked "Refunds are never paid in cash" first for "how long do refunds take?", and the substitution rule picked FAQ-006 (no "30 days") for T04. Consequence: T04 cites only `POL-RETURNS-01` (spec trace expected `FAQ-001, POL-RETURNS-01`); the test only requires "30 days" |
| D3 | Rule 5 FAQ-generic keyword list | Added `which items` | Needed for the spec's own paraphrase "Which items can't I return?" -> `faq_policy` |
| D4 | Spec 9.3 comment says T08 scores caps +2 | The caps bonus does not fire for T08 (4 of 10 words are all-caps, below 60%) | Arithmetic note in the spec is inaccurate; T08 is still `angry` (score 6 >= 3) without it |
| D5 | `maybe_escalate` triggers | Failure-count and negativity triggers do not fire for plain successful replies (`order_status`, `faq_answer`, `smalltalk`) or `out_of_scope` | Spec 9.6 says never escalate for those; failure-count only counts failure replies (`faq_no_answer`, `unclear`, `order_not_found`) |
| D6 | `AgentState` fields | Added `session_tools` (unique tools used this session, for the hand-off summary) and `started_at` (turn latency) | Needed by spec 12.2 and 12.3 |
| D7 | Tool returns `OrderResult.model_dump()` | `model_dump(mode="json")`; create_ticket / escalate tools add `ok` | Keeps state serialisable by the checkpointer; lets tool failures be reported without exceptions |
| D8 | Template list | Added kind `return_ticket_failed` and sentences for `escalation_failed` / `already_escalated` | Honest replies when a ticket or escalation call fails or the session is already escalated |
| D9 | File tree | Added `rag/calibration.py` (shared query lists), `agent/polish.py` (LLM validators), `tests/test_llm_layer.py` | Shared by script and tests; keeps LLM logic out of `nodes.py` |
| D10 | Ruff line length | 120 | Readability of long template strings |

## B. Scope reductions
- Email and WhatsApp channels are not built (web chat only).
- No analytics dashboard.
- No automated refunds, cancellations or address changes: humans decide.
- Live Gemini run, NotebookLM notes and ChatGPT cross-check are **not done** (no key / not possible for the builder); see the hand-back checklist.

## C. Known limitations (details in `docs/VERIFICATION_AND_LIMITATIONS.md`)
Rule-based intent routing; lexical (not semantic) hashing embeddings; free-tier Gemini limits; per-session memory only; English only; identity = order id + email; no real carrier integration; SQLite single writer; 20-FAQ knowledge base; no load test.

---
# v2 additions

## D. v2 deviations from the original spec (the brief wins; v1 behaviour is preserved with `LLM_MODE=off`)
| # | v1 / spec | v2 | Why |
|---|---|---|---|
| D11 | Rule-based intent routing, LLM only polishes | LLM-first tool-calling agent (`brain/`), rules only as guard-rails; the v1 pipeline remains selectable (`LLM_MODE=off`) and still passes the 15 spec scenarios (`tests/scenarios.csv` byte-identical to v1) | Requested improvement; spec scenarios remain the regression gate |
| D12 | No write actions | cancel / change address / return, each confirm-then-act; refunds > $100 human-approved | Requested; brief's "humans decide" is kept for money (approval) |
| D13 | Identity = order id + email | Guests: read-only single order (id + typed email). Signed-in: email OTP (simulated inbox in non-prod) | Order id + email cannot safely authorise changes |
| D14 | SQLite, `max()+1` ids | SQLite or Postgres/Neon, `counters` table ids | Concurrency-safe on a real server DB |
| D15 | Default model `gemini-2.5-flash` | `gemini-3.8-flash` + fallbacks | 2.5 models are legacy/limited on the free tier (checked at ai.google.dev, Nov 2026) |
| D16 | Ruff E501 enforced | E501 ignored (formatter still wraps code) | Long prose/regex/CSS literals |
| D17 | Offline Streamlit single page | Multi-page app; chat round-trip verified with Playwright (screenshots), AppTest covers page rendering only | AppTest does not drive `st.chat_input` inside `st.navigation` pages |

## E. v2 known limitations / not verified here
- **Live Gemini was not run** (no key in the build environment). Tool-calling code follows the current langchain-google-genai 4.5 API and is exercised with a scripted model and the demo brain; `python scripts/run_eval_v2.py --mode live` is the check to run with your key. Model names may change - edit `GEMINI_MODEL`.
- **Neon itself was not reached** (network allow-list). Everything Postgres-specific was run against local PostgreSQL 16, including the Postgres LangGraph checkpointer; `scripts/verify_database.py` verifies your Neon project.
- Gemini semantic retrieval is built but untested against the real embedding API; `MIN_SEMANTIC_SCORE=0.65` is an uncalibrated default (offline fallback is automatic).
- "Streaming" shows live tool progress and then streams the **validated** reply word-by-word; tokens are not streamed straight from the model, because the fact-checker must see the full draft first.
- The offline demo brain is keyword-based: it demonstrates the product and powers tests, it is not a substitute for Gemini quality on free-form language.
- Demo inbox (OTP shown in UI) and the shared demo staff password (`DEMO_AGENT_PASSWORD`) are non-production conveniences; production would send email/SMS and use real staff SSO, per-user passwords and a token revocation list. Staff tokens are stateless (sign-out only clears the browser session), the lock-out message reveals that an account exists, and both apps reach the API with one shared service key.
- No load/soak test; free Neon limits apply; English only.
