# handoff_summary

- **Purpose:** Human-readable hand-off summary
- **Inputs:** facts_json
- **Output format:** plain text, 90 words or fewer
- **Model/temperature:** Gemini (GEMINI_MODEL), temperature 0, seed 42
- **Used by:** agent/polish.py (validated; deterministic template is the fallback)
- **Prompt version:** v1

<!-- /header -->

Write a hand-off summary for a human agent in 90 words or fewer. Include: issue, order id and status (if known), ticket id, sentiment, what the bot already tried, recommended next step. Facts: {{facts_json}}
