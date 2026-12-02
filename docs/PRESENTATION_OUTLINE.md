# Presentation outline (12 slides, with speaker notes)

1. **Title** - SupportPilot: autonomous AI customer support agent. *Notes:* name, college, project goal in one sentence.
2. **The problem** - QuickCart: 5,000 chats/week, replies > 24 h, mostly repeat questions. *Notes:* why instant answers plus safe hand-off matter.
3. **Users and channels** - personas table; web chat built, email/WhatsApp future. *Notes:* research report section 1.
4. **Research** - RAG, ReAct/tool calling, LangGraph, OWASP LLM risks, NIST AI RMF, industry data (Zendesk). *Notes:* 12 sources; vendor stats are claims.
5. **Solution overview** - four capabilities: FAQ with sources, order lookup, tickets, human escalation. *Notes:* show the architecture picture.
6. **Architecture** - `docs/architecture.png`. *Notes:* UI -> FastAPI -> LangGraph -> tools -> SQLite/Chroma; Gemini optional.
7. **The agent** - 13 ordered intent rules, sentiment, escalation rules, memory. *Notes:* explainable; every reply kind is a template.
8. **Knowledge base and RAG** - 20 FAQs + 5 policies = 38 chunks; grounding gate; calibration table. *Notes:* the football/movie false positives that led to threshold 0.20.
9. **Safety and privacy** - synthetic data, email+order id, identical errors, masked logs, injection refusal, humans decide returns > 100 USD. *Notes:* OWASP mapping.
10. **Testing** - 15 scenarios + answer key, 195 tests, junk-LLM proof. *Notes:* show `reports/eval_report.md`.
11. **Live demo** - follow `docs/DEMO_SCRIPT.md`.
12. **Limitations and next steps** - rule-based routing, lexical embeddings, single-session memory; next: OTP login, semantic embeddings, email channel. *Notes:* be ready to explain every limitation.
