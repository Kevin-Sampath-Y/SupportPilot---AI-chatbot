# Architecture

![Architecture](architecture.png)

Source: `docs/architecture.mmd` (render: `mmdc -i docs/architecture.mmd -o docs/architecture.png`).

## Request flow
1. The Streamlit UI sends `POST /chat {session_id, message, fault?}` to the FastAPI app.
2. `/chat` (a **sync** endpoint, because the agent calls the same server over HTTP) runs the LangGraph agent with `thread_id = session_id`; the `SqliteSaver` checkpointer restores memory (order id, email, pending intent, failed attempts, escalation state, messages).
3. Graph: `load_context -> guard_input -> understand -> handler -> maybe_escalate -> compose_reply -> guard_output -> persist_turn`.
4. Handlers call four LangChain `StructuredTool`s through `call_tool` (audit record + log line). Order, ticket and escalation tools reach `/v1` over HTTP (`HttpSupportClient`, 1 retry on 5xx/timeout); `search_kb` queries Chroma.
5. `ChatResponse` returns the reply plus intent, confidence, sentiment, tools used, sources, ticket/escalation ids and latency.

## Agent graph
`understand` extracts entities, scores sentiment and classifies intent with the 13-rule ordered classifier. `route_by_intent` picks one of seven handlers: `handle_order_status`, `handle_return`, `handle_faq`, `handle_complaint`, `handle_human`, `handle_out_of_scope`, `handle_unclear`. `maybe_escalate` (rules in `agent/escalation.py`) creates a ticket if none exists, builds the hand-off summary and calls `escalate_to_human`.

## ER diagram (SQLite)
```mermaid
erDiagram
  customers ||--o{ orders : places
  orders ||--|{ order_items : contains
  tickets ||--o{ escalations : "escalated as"
  customers { string customer_id PK string full_name string email UK datetime created_at }
  orders { string order_id PK string customer_id FK string status date order_date date shipped_date date delivered_date date expected_delivery_date string carrier string tracking_number numeric total_amount string currency string delay_reason }
  order_items { int item_id PK string order_id FK string sku string product_name int quantity numeric unit_price }
  tickets { string ticket_id PK string customer_email string order_id string ticket_type string priority string status string subject text description datetime created_at string session_id }
  escalations { string escalation_id PK string ticket_id FK string session_id string reason text summary string customer_email string order_id string sentiment string status datetime created_at }
```

## Endpoints
| Method and path | Purpose | Notes |
|---|---|---|
| `GET /health` | liveness | no key |
| `GET /v1/orders/{order_id}?email=` | order lookup | needs `X-API-Key`; 404 `ORDER_NOT_FOUND` for unknown id **and** wrong email (identical body); 422 `INVALID_ORDER_ID`; 503 with `X-Fault: orders_down` (non-prod) |
| `POST /v1/tickets`, `GET /v1/tickets/{id}` | tickets | ids `TKT-000001...` |
| `POST /v1/escalations`, `GET /v1/escalations?limit=` | hand-offs | ids `ESC-000001...`; 404 if ticket unknown |
| `POST /chat` | one agent turn | sync endpoint |
| `GET /chat/{session_id}/history` | stored conversation | from the checkpointer |

## Knowledge base and retrieval
38 chunks (20 FAQ + 18 policy sections). Offline 384-dim hashing embeddings (md5 of stemmed content tokens, signed, L2-normalised). Retrieval = Chroma cosine pool + lexical rerank; grounded only if the best cosine >= 0.20 and the query shares a content token with the final top hit.

## Memory
Short-term memory only: LangGraph `SqliteSaver` keyed by session id. A new session id is a clean slate.

---
# v2 architecture
![v2](architecture.png)

Turn lifecycle (`brain/graph.py`): **prepare** (sanitise, injection screen, resolve identity from the signed token, sentiment + escalation triggers, load order history, run a confirmed
action deterministically) → **llm_step** (system prompt + SESSION CONTEXT + recent dialogue + tool loop) ⇄ **tool_step** (access-controlled tools) → **verify** (policy escalation, fact check) →
optional **repair** → **finish** (fallback composer if still unsupported, redaction, memory update, folding old turns into a summary). State is checkpointed per `session_id` (Postgres or SQLite).
See [V2_UPGRADE.md](V2_UPGRADE.md) for the guard-rail table.
