# reply_polish

- **Purpose:** Warmer wording without changing any fact
- **Inputs:** reply
- **Output format:** plain text
- **Model/temperature:** Gemini (GEMINI_MODEL), temperature 0, seed 42
- **Used by:** agent/polish.py (validated; template text is the fallback)
- **Prompt version:** v1

<!-- /header -->

Rewrite the reply in a warmer tone without changing any fact. Keep every id, number, date and status word exactly. Do not add information. Reply: {{reply}}
