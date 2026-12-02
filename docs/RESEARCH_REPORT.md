# SupportPilot — Research Report

*Project 01 · Autonomous AI Customer Support Agent · Internship capstone*
*All company, customer and order data in this project is synthetic. QuickCart is a fictional retailer.*

## 1. Problem, audience, channels and common problems

**Problem.** QuickCart, a mid-size online retailer, handles about 5,000 support chats a week. Most are repeat questions about orders, returns and refunds, and replies take more than 24 hours (figures from the project brief). Management wants routine queries resolved instantly and hard cases handed to staff with full context.

**Target audience (personas).**

| Persona | Typical need | What "good" looks like |
|---|---|---|
| Waiting buyer | "Where is my order?" | Instant status from real order data, tracking number, expected date |
| Returner | "Can I send this back?" | Policy answer plus an actual return ticket when eligible |
| Upset customer | Late or damaged order, repeated contact | Apology, no repeating themselves, fast human hand-off with context |
| Browser / pre-purchase | Shipping cost, payment, international | Short, sourced policy answers |
| Support agent (internal user) | Receives escalations | A hand-off summary with order, ticket, sentiment and next step |

**Channels.** The prototype implements web chat (Streamlit UI backed by a FastAPI service). Email and WhatsApp are future work; the agent core is channel-independent because it is exposed through a single `/chat` endpoint keyed by `session_id`.

**Common problems (and where SupportPilot answers them).**

1. Order status and delays → `get_order_status` tool over the order API.
2. Returns and refunds → policy rules (30-day window, 100 USD human-review threshold) plus `create_ticket`.
3. Policy and FAQ questions → RAG over a knowledge base with source references.
4. Anger and complaints → empathy template, ticket, `escalate_to_human` with a summary.
5. Anything the bot does not know → say so, do not guess, escalate after repeated failure.

## 2. Research method and tools

The brief asks for at least two research tools. This project used (a) web search and page fetching by the building assistant (Claude), whose sources are listed in Section 8 and were each opened during the build, and (b) the vendor documentation for each library used. ChatGPT / Gemini cross-checks and NotebookLM notes are **to be completed by Kevin** (see `docs/AI_USAGE_LOG.md`); no output from those tools is claimed here.

## 3. Technology survey

### 3.1 Retrieval-augmented generation (RAG)
Lewis et al. introduced retrieval-augmented generation, which combines a pre-trained sequence-to-sequence model (parametric memory) with a dense vector index searched by a neural retriever (non-parametric memory). They report state-of-the-art results on three open-domain question-answering tasks and more specific, diverse and factual generation than a parametric-only baseline [1]. For customer support the lesson is practical: facts such as "30 days" or "5 to 7 business days" should come from retrieved company text rather than from model memory, so answers can cite a source and be corrected by editing the knowledge base. SupportPilot therefore answers FAQ questions from retrieved chunks and prints a `Sources:` line.

Chroma, the vector store used here, is open-source data infrastructure that stores documents with metadata, supports similarity search with metadata filters, can run locally or self-hosted, and is licensed under Apache 2.0 [6]. Running it as a local persistent client keeps the whole project installable with `pip` and no server.

### 3.2 Reasoning and tool calling
ReAct showed that interleaving reasoning with task-specific actions (for example calls to a Wikipedia API) reduces fabricated content and compounding errors compared with reasoning alone, and makes traces easier to interpret [2]. Toolformer showed that a language model can learn when and how to call external tools such as a calculator, search engines or a question-answering system through simple API calls [3]. SupportPilot applies the same principle in a deliberately conservative way: the agent has exactly four tools (`search_kb`, `get_order_status`, `create_ticket`, `escalate_to_human`), every call is logged with masked arguments, and tool results — not model text — are the only source of order facts.

### 3.3 Agent orchestration with LangGraph
LangGraph is described by its documentation as a low-level runtime for long-lived, stateful agents in which workflows are graphs of shared state, nodes and edges that can mix fixed code steps with LLM-driven ones. It provides checkpointing for durable execution, pauses for human-in-the-loop review, and short-term (per thread) and long-term memory [5]. These map directly onto the capstone needs: a fixed pipeline of guard, understand, handle, escalate, compose and persist nodes; a SQLite checkpointer for per-session memory (`thread_id = session_id`); and escalation as an explicit human-in-the-loop exit.

### 3.4 API layer
FastAPI is a Python web framework built on standard type hints that validates and converts parameters from their declarations and generates OpenAPI/JSON-Schema documentation automatically [7]. It is used for the "dummy order API" (`/v1`) and the chat endpoint. Because the agent calls this API over HTTP, the order service can be made to fail on purpose (an `X-Fault` header), which is how the "order API is down" scenario is tested.

### 3.5 Chat interface
Streamlit provides chat elements — `st.chat_message` for message containers and `st.chat_input` for the input box — designed for conversational apps [9]. The UI adds session history, a "New chat" action, per-reply diagnostics and an outage toggle.

### 3.6 The LLM and its limits
The optional language-model layer uses Gemini through the free tier. Gemini API limits are measured per project (not per key) along requests per minute, input tokens per minute and requests per day; exceeding any one triggers a rate-limit error, and the free tier has the lowest limits [8]. This shaped a key design decision: **the LLM is never required.** All 15 acceptance scenarios pass offline with deterministic rules and templates, and every model output is validated and discarded if it adds, drops or alters a fact.

### 3.7 Guardrails and responsible AI
The OWASP Top 10 for LLM and Gen AI applications (2025 edition) lists, among others, Prompt Injection (LLM01), Sensitive Information Disclosure (LLM02), Improper Output Handling (LLM05), Excessive Agency (LLM06), System Prompt Leakage (LLM07) and Misinformation (LLM09) [4]. SupportPilot's controls map to these: an injection-pattern detector that routes to a fixed refusal (LLM01); an order lookup that needs both order id and matching email, identical errors for "no such order" and "wrong email", and masked logs (LLM02); an output guard that redacts foreign emails, blocks secrets/SQL and foreign order ids (LLM05, LLM07); only four narrow tools and no automatic refunds (LLM06); and grounding gates plus "I don't know" behaviour (LLM09). The NIST AI Risk Management Framework, released on 26 January 2023 for voluntary use, frames managing AI risk to individuals, organisations and society as a trustworthiness exercise [10]; the project's human-in-the-loop rule (humans decide high-value refunds and all escalations) follows that spirit.

## 4. Industry and competitor notes

Zendesk's 2026 CX Trends report (press release dated 18 November 2025) reports that 81% of consumers want agents to pick up a conversation without making them backtrack, 74% get frustrated when they must repeat information, 85% of CX leaders say customers will drop brands that cannot resolve issues on first contact, 74% of consumers expect 24/7 service because of AI, and 95% expect an explanation for AI-made decisions [11]. Each statistic is the vendor's own survey claim and should be read as such. They support three SupportPilot features: **session memory** (do not make the customer repeat the order number), **instant first-contact answers**, and **transparency** (the `Sources:` line and the "Details" panel showing intent, tools and sources).

A Nucleus Research report (published 18 March 2026) on Zendesk AI customers, based on interviews and a survey of more than 30 customers, says automated case resolutions rose to "more than double", average CSAT rose from 81.2 to 85.3, and teams saved an average of 5.5 hours per week [12]. This is a small, vendor-related sample, so it is used only as directional evidence that routine-ticket automation can pay off, not as a target SupportPilot claims to meet. Commercial platforms already bundle AI agents; the contribution of this capstone is a transparent, testable, offline-capable reference implementation whose behaviour can be explained line by line.

## 5. Design decisions

| Decision | Reason | Evidence |
|---|---|---|
| Deterministic core, LLM optional | Reproducible grading; free-tier limits [8]; no scenario depends on a model | Junk-LLM tests still pass 15/15 |
| Rule-ordered intent classifier | Explainable in a viva; each message maps to one rule | `agent/intent.py`, `tests/test_nlu_intent.py` |
| Grounding gate = score threshold AND lexical overlap | A similarity score alone let unrelated questions through | `reports/calibration.md` |
| Orders only through HTTP `/v1` | Real "API integration"; enables outage simulation | `clients/support_api.py`, scenario T15 |
| One identical 404 for wrong email and unknown id | Prevents account enumeration (OWASP LLM02 spirit) [4] | `tests/test_api.py` |
| Humans decide high-value returns | Human-in-the-loop requirement of the brief [10] | `handle_return`, `escalation.py` |
| SQLite + local Chroma | One developer, no Docker, runs from a clean clone | `requirements.txt` |

## 6. What was tried and changed during the build

- Retrieval initially used a plain cosine threshold of 0.12; calibration showed two unrelated questions ("who won the football match", "can you recommend a good movie") were wrongly grounded through single shared words, so the threshold was raised to 0.20.
- A cosine-only ranking returned "Refunds are never paid in cash" for "how long do refunds take?"; a small lexical rerank (Jaccard overlap with the FAQ question or policy heading, plus a bonus for "days" answers on when/how-long questions) fixed this. See `docs/LIMITATIONS.md` for the deviation record.

## 7. Limits of this research

The sources are documentation, two arXiv papers and two vendor/analyst items; no peer-reviewed study of customer-support deployments was reviewed. Vendor statistics are marketing-adjacent. The knowledge base is synthetic, so no claim about real resolution rates is made.

## 8. References (each page was opened during the build)

1. Lewis, P. et al. (2020). *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks.* arXiv:2005.11401. https://arxiv.org/abs/2005.11401
2. Yao, S. et al. (2022). *ReAct: Synergizing Reasoning and Acting in Language Models.* arXiv:2210.03629. https://arxiv.org/abs/2210.03629
3. Schick, T. et al. (2023). *Toolformer: Language Models Can Teach Themselves to Use Tools.* arXiv:2302.04761. https://arxiv.org/abs/2302.04761
4. OWASP GenAI Security Project. *2025 Top 10 Risk & Mitigations for LLMs and Gen AI Apps.* https://genai.owasp.org/llm-top-10/
5. LangChain. *LangGraph overview.* https://docs.langchain.com/oss/python/langgraph/overview
6. Chroma. *Introduction.* https://docs.trychroma.com/docs/overview/introduction
7. FastAPI documentation. https://fastapi.tiangolo.com/
8. Google. *Gemini API rate limits.* https://ai.google.dev/gemini-api/docs/rate-limits
9. Streamlit. *Chat elements.* https://docs.streamlit.io/develop/api-reference/chat
10. NIST. *AI Risk Management Framework.* https://www.nist.gov/itl/ai-risk-management-framework
11. Zendesk (18 Nov 2025). *Contextual intelligence becomes the new standard for exceptional customer experience in 2026* (2026 CX Trends press release). https://www.zendesk.com/newsroom/press-releases/contextual-intelligence-becomes-the-new-standard-for-exceptional-customer-experience-in-2026/
12. Nucleus Research (18 Mar 2026). *The Quantifiable Impact of Zendesk AI Solutions.* https://nucleusresearch.com/research/single/the-quantifiable-impact-of-zendesk-ai-solutions/
