# Privacy and safety controls

| Control | Where | Proof |
|---|---|---|
| Synthetic data only; every email ends in `@example.com`; no `@` in `kb/` | `db/seed.py`, `kb/` | `tests/test_rag.py::test_kb_text_rules` |
| Order lookup needs **both** order id and matching email (case-insensitive) | `db/repository.py`, `/v1/orders` | `tests/test_api.py` |
| Identical 404 body for "no such order" and "wrong email" (no account enumeration) | `api/routers/orders.py` | `test_wrong_email_and_unknown_id_have_identical_bodies`, scenarios T02/T03 |
| Identical customer wording for both cases; no status, amount or name | `templates.py` (`order_not_found`) | `tests/test_templates.py` |
| Internal API protected by `X-API-Key` | `api/deps.py` | `test_missing_key_is_401` |
| Emails masked in logs, tool-call records and hand-off summaries (`a***@example.com`) | `guardrails.mask_email`, `tools._safe_args` | `test_tool_calls_never_contain_full_emails` |
| Prompt-injection detection (11 patterns) routes to a fixed refusal; no tools run | `guardrails.py`, `intent.py` rule 1 | `tests/test_guardrails.py`, scenario T12 |
| Off-topic requests are politely redirected | intent rule 9 | scenario T11 |
| Output guard: redact foreign emails, block secrets/SQL, block foreign order ids | `guard_output` | `test_guard_*` |
| LLM receives only the message and KB excerpts, never order records or other customers' data; all outputs validated | `polish.py` | `tests/test_llm_layer.py` (junk-LLM, 15/15) |
| **Human in the loop:** escalation on explicit request, anger/complaint, repeated failure, tool failure, high-value return (> 100 USD). Returns above the threshold are never auto-processed; the bot only creates a ticket and a human decides. The bot never says "approved". | `escalation.py`, `handle_return` | scenarios T07-T10, T15; `test_high_value_return_creates_ticket_and_escalates` |
| Sessions are isolated; memory is per `session_id` and stored only in the local checkpoint DB | `graph.py` | `test_second_session_does_not_see_first_sessions_memory` |
| Secrets: `.env` is git-ignored, only `.env.example` ships, the API key is read from the environment | `.gitignore`, `config.py` | `grep` in the checklist |

**Residual risks:** see `docs/VERIFICATION_AND_LIMITATIONS.md` (customer identity is only order id + email; a real system needs login/OTP; chat transcripts are kept locally for quality review).

## v2 controls
| Control | Where | Proof |
|---|---|---|
| OTP login: HMAC-hashed codes, 10-min expiry, 5 attempts, single use; identical response for unknown emails | `services/auth.py` | `tests/test_v2_api.py` (OTP tests) |
| Signed expiring customer token; never stored in the checkpoint | `services/auth.py`, `brain/nodes.py::prepare` | `test_me_orders_requires_token_and_rejects_forgery` |
| Identity never comes from the model; guest email must have been typed by the customer | `brain/tools.py` | `test_guest_cannot_use_an_email_they_never_typed` |
| Cross-customer access returns "not found" | `api/routers/customers.py` | `test_cannot_act_on_someone_elses_order`, `test_order_history_is_only_the_customers_own` |
| Confirm-then-act; wrong/forged action id does nothing | `brain/actions.py`, `nodes.prepare` | `test_confirm_then_act_cancel`, `test_button_action_with_wrong_id_does_nothing` |
| Fact checker: ids, amounts, day-counts, unconfirmed "done" claims | `brain/factcheck.py` | `test_fact_check_repairs_then_falls_back`, `test_unconfirmed_action_claim_is_caught` |
| Human approval for refunds > $100; human takeover silences the bot | `db/repository.py`, `/v1/console` | `test_high_value_return_*`, `test_human_takeover_silences_the_bot` |
| Prompt injection: no tools, fixed refusal | `brain/nodes.py` | `test_prompt_injection_is_blocked_without_calling_tools`, eval C08 |
| Staff routes need a signed agent token; customer and staff tokens are not interchangeable; staff actions are attributed to the signed-in agent; passwords are scrypt-hashed with lock-out | `services/agent_auth.py`, `api/deps.py` | `tests/test_agent_auth.py` |
| Transcript stored for the console with masked tool args | `ChatLog`, `agent/service.py` | `test_transcript_is_persisted_for_the_console` |
