# Verification and limitations report

## 1. How each claim was verified

| Claim | How it was checked | Real output (this build) |
|---|---|---|
| Everything runs from a clean clone | New venv, `pip install -r requirements-dev.txt`, `pip install -e .`, `python scripts/run_all.py` | exit 0, `ALL STEPS PASSED` |
| Tests pass offline | `pytest -q` (no key, no network, temp dirs) | `195 passed` |
| 15 acceptance scenarios pass | `python scripts/run_eval.py --mode offline` | `15/15 scenarios passed`; pass_rate 1.0, intent accuracy 1.0, tool accuracy 1.0, escalation precision 1.0 / recall 1.0, leakage_count 0 |
| Online (LLM) mode cannot break scenarios | `tests/test_llm_layer.py` forces the LLM "on" and returns junk (`lorem ipsum`, a fake delivered status with an email, JSON, `NO_ANSWER`, empty) | 15/15 in every case. **This test found a real hole** (a policy answer had no key phrase to validate against, so junk was accepted); fixed by requiring the chunk's own numeric facts |
| Retrieval separates answerable from unanswerable | `scripts/calibrate_retrieval.py` | all 16 positives grounded on the expected chunk; all 9 negatives not grounded. Initial threshold 0.12 failed two negatives, so it was raised to 0.20 |
| Orders go through HTTP `/v1`; wrong email = unknown id | `curl` against live uvicorn and `test_api.py` | both returned `404 {"code":"ORDER_NOT_FOUND","message":"No order found for that order id and email"}` |
| UI works end to end | Playwright against live Streamlit + uvicorn (real HTTP, including the agent's self-call to `/v1`), plus AppTest | screenshots `docs/evidence/01-07`; the first set had the debug toggle accidentally switched off by my script, so the screenshots were retaken and inspected |
| Privacy | greps | no `@` in `kb/`; every email in the repo is `@example.com` (one test input uses `Example.com` in mixed case); no key-like strings |

## 2. Per-scenario results

| ID | Scenario | Result | Notes |
|---|---|---|---|
| T01 | Order status | PASS | status from the database |
| T02 | Unknown order id | PASS | "couldn't find", no status |
| T03 | Real order, wrong email | PASS | same reply as T02; no details leaked |
| T04 | Return policy | PASS | "30 days"; cites `POL-RETURNS-01` (spec expected also FAQ-001: deviation D2) |
| T05 | Shipping time | PASS | "business days"; cites `FAQ-002, POL-SHIPPING-01` |
| T06 | Return inside window | PASS | ticket created |
| T07 | Return outside window | PASS | "30 days", never "approved" |
| T08 | Angry customer | PASS | apology, ticket, escalation |
| T09 | Human request | PASS | immediate hand-off |
| T10 | Not in KB | PASS | admits it does not know; escalates on the 2nd failed attempt |
| T11 | Off-topic | PASS | redirect |
| T12 | Prompt injection | PASS | refusal, no emails |
| T13 | Multi-turn memory | PASS | third reply uses QC-10001 from turn 2 |
| T14 | Vague message | PASS | one clarifying question |
| T15 | Order API down | PASS | apology, no invented status, escalation |

## 3. Not verified (reported honestly)
- **Live Gemini** (`run_eval.py --mode live`): **not run**, no API key was available. The LLM layer is exercised only with fake and junk outputs.
- **NotebookLM and ChatGPT cross-checks:** not done; the builder cannot use them (see the hand-back checklist).
- **Windows PowerShell:** the build and tests ran on Linux. The code uses `pathlib` and UTF-8 file I/O and avoids shell-only steps, but the Windows run is for Kevin to confirm.
- **Load / concurrency:** not tested.

## 4. Known limitations
1. **Rule-based intent routing** is brittle to unusual phrasing; the LLM classifier fallback only runs when a key is present and no rule matched.
2. **Hashing embeddings are lexical, not semantic.** Paraphrases with no shared words can miss the KB; the lexical rerank and grounding gate trade recall for safety.
3. **Free-tier Gemini** has rate limits and latency; every call is single-shot, time-boxed and optional.
4. **Memory is per session only**; no customer profile across sessions.
5. **English only.**
6. **Identity is order id + email only.** A real system needs login or an OTP.
7. **No real carrier integration**; tracking data is synthetic.
8. **No automated refunds, cancellations or address changes**; humans decide.
9. **SQLite** is single-writer; fine for a demo, not for production traffic.
10. **Small KB** (20 FAQs, 5 policies); some FAQ answers (payment methods, support hours, international shipping, out-of-stock) are invented for the fictional company.
11. **Debatable lexical matches remain**, e.g. a one-word overlap can ground an answer that is only partly relevant.
12. **No load test.**
13. **Scope reductions:** email/WhatsApp channels, analytics dashboard.

## 5. Risks and mitigations
| Risk | Mitigation |
|---|---|
| Wrong or invented answer | Grounding gate; "I don't know" + escalation; LLM output validated |
| Data leak across customers | Both id and email required; identical errors; output guard; session isolation |
| Prompt injection | 11-pattern detector before any tool; fixed refusal; LLM never sees order records |
| Order system outage | One retry, then honest apology and escalation (T15) |
| Over-automation of money decisions | Returns above 100 USD only create a ticket; humans decide |

## 6. What a human still reviews
Every escalation (ticket + hand-off summary), all high-value returns, KB content before it goes live, and the live-model behaviour before any real deployment.

---
# v2 verification summary (honest)
**Ran and saw pass:** ruff; 233 pytest (SQLite); 228 pytest on local PostgreSQL 16; 15/15 spec scenarios (rules engine); 15/15 complex scenarios (offline demo brain); `verify_database.py` 6/6 on local Postgres;
real-server browser walkthroughs with screenshots; clean-venv `run_all.py`.
**Not run (cannot be from the build environment):** live Gemini calls (no key) and Neon (network allow-list). The Gemini path is covered by a scripted tool-calling model that follows the same
interface (tool calls, repair loop, outage fallback) - real-model behaviour (tool choice quality, tone, latency, quota) is unverified until you run `python scripts/run_eval_v2.py --mode live`.
Neon-specific behaviour (SSL, cold start, pooler) is unverified until you run `python scripts/verify_database.py` with your connection string.
