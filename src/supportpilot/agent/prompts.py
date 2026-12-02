"""Prompt library loader: prompts/v1/*.md with {{var}} placeholders."""

import re
from pathlib import Path

PROMPT_VERSION = "v1"
PROMPT_DIR = Path(__file__).resolve().parents[3] / "prompts" / PROMPT_VERSION


def load_prompt(name: str, version: str | None = None, **variables: str) -> str:
    """Read prompts/v1/{name}.md (body after the header block) and fill {{var}} placeholders.

    Raises KeyError for a placeholder with no supplied variable.
    """
    folder = PROMPT_DIR.parent / version if version else PROMPT_DIR
    raw = (folder / f"{name}.md").read_text(encoding="utf-8")
    body = raw.split("<!-- /header -->", 1)[-1].strip()

    def _sub(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in variables:
            raise KeyError(key)
        return str(variables[key])

    return re.sub(r"\{\{(\w+)\}\}", _sub, body)
