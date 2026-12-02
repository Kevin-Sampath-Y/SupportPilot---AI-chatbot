# Versions and reproducibility record

| Item | Value |
|---|---|
| Python used for the build and verification | 3.13.18 (project supports 3.11-3.13) |
| Seed | 42 (`SEED`, Faker seed, hashing embeddings are deterministic, LLM temperature 0) |
| Prompt version | v1 |
| Gemini model id (default, not exercised) | `gemini-2.5-flash` |
| Embedding backend | `hashing` (384-dim, offline) |
| `MIN_RETRIEVAL_SCORE` | 0.20 (calibrated; spec default 0.12) |
| Retrieval | Chroma cosine, pool 12, lexical rerank, top-k 4 |

## Installed package versions (all spec pins installed exactly; no substitutions)

```
fastapi==0.163.1            uvicorn==0.54.0
pydantic==2.14.3            pydantic-settings==2.16.3
SQLAlchemy==2.1.8           httpx==0.28.1
langgraph==1.2.22           langgraph-checkpoint-sqlite==3.1.3
langchain-core==1.8.1       langchain-google-genai==4.5.0
chromadb==1.5.9             streamlit==1.67.0
PyYAML==6.0.3               python-dotenv==1.2.4
Faker==40.54.0              pytest==9.2.0              ruff==0.17.5
```

Every model call is logged to `data/logs/events.jsonl` (`llm_call`: model, prompt version, temperature 0, seed 42, ok, latency); turns and tool calls are logged too, with emails masked.

## v2 additions
```
psycopg[binary]==3.3.9      psycopg-pool==3.3.3      langgraph-checkpoint-postgres==3.2.1
pixeltable-pgserver==0.7.2   (optional, local Postgres for testing only; not in requirements)
```
Default model `gemini-3.5-flash-lite`, fallback `gemini-3.1-flash-lite` (stable list at ai.google.dev, Nov 2026).

| App version | 2.1.0 (customer app and agent workspace split, staff accounts and login) |
