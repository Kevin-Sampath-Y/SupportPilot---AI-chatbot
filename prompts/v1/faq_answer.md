# faq_answer

- **Purpose:** Compose a short answer strictly from retrieved excerpts
- **Inputs:** excerpts, message
- **Output format:** max 3 sentences, or exactly NO_ANSWER
- **Model/temperature:** Gemini (GEMINI_MODEL), temperature 0, seed 42
- **Used by:** agent/polish.py (validated; extractive answer is the fallback)
- **Prompt version:** v1

<!-- /header -->

Answer the question using ONLY the excerpts. Quote the numbers exactly. If the excerpts do not answer it, reply exactly `NO_ANSWER`. Max 3 sentences. Excerpts: {{excerpts}} Question: <user_message>{{message}}</user_message>
