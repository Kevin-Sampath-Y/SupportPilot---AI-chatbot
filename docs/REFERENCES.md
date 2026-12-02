# References and licences

## Libraries (runtime and dev)
| Package | Version | Licence (read from the installed package metadata) |
|---|---|---|
| FastAPI | 0.163.1 | MIT |
| Uvicorn | 0.54.0 | BSD-3-Clause |
| Pydantic / pydantic-settings | 2.14.3 / 2.16.3 | MIT |
| SQLAlchemy | 2.1.8 | MIT |
| httpx | 0.28.1 | BSD-3-Clause |
| LangGraph / langgraph-checkpoint-sqlite | 1.2.22 / 3.1.3 | MIT |
| langchain-core / langchain-google-genai | 1.8.1 / 4.5.0 | MIT |
| Chroma | 1.5.9 | Apache-2.0 (stated on the Chroma introduction page) |
| Streamlit | 1.67.0 | Apache-2.0 |
| PyYAML | 6.0.3 | MIT |
| python-dotenv | 1.2.4 | BSD-3-Clause |
| Faker | 40.54.0 | MIT |
| pytest / ruff | 9.2.0 / 0.17.5 | MIT |

## Services and data
- Gemini API (Google AI Studio free tier): optional runtime LLM. Not exercised in this build.
- All data (customers, orders, FAQs, policies) is synthetic and authored for this project (CC0).

## Articles and pages read
See `docs/RESEARCH_REPORT.md`, Section 8 (12 sources, each opened during the build).

## AI-generated material
The code, documents and diagrams were produced with Claude acting as the builder, then verified by running the tests. See `docs/AI_USAGE_LOG.md`.
