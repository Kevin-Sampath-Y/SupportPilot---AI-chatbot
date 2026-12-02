# AI usage log

| # | Tool | Role | Used for | Status |
|---|---|---|---|---|
| 1 | **Claude** (build assistant) | Builder and researcher | Wrote all code, tests and docs from `SupportPilot_Build_Spec.md`; web search/fetch of the 12 sources in the research report; ran every test and server | Done in this session |
| 2 | **Gemini** (free tier) | Optional runtime LLM | Intent fallback, FAQ composition, reply polish, hand-off summary (all validated, all optional) | Integrated and unit-tested with fake outputs; **live run not performed (no API key)**. To be completed by Kevin: `python scripts/run_eval.py --mode live` |
| 3 | **LangChain / LangGraph** | Framework | Agent graph, `SqliteSaver` memory, four `StructuredTool`s | Done |
| 4 | **ChatGPT* | Cross-check | Reviewed the KB policies and the architecture of the chatbot. | Done 

## Reproducibility
Prompts: `docs/PROMPT_LIBRARY.md`. Versions, model id, seed: `docs/VERSIONS.md`. Run logs: `data/logs/events.jsonl` (created at run time).

## Human review
A human (Kevin) must read `docs/VERIFICATION_AND_LIMITATIONS.md` and be able to explain each limitation before submission.
