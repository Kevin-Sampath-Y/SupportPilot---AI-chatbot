"""Print retrieval scores for positive and negative queries and write reports/calibration.md."""

import sys
from pathlib import Path

from supportpilot.config import get_settings
from supportpilot.rag.calibration import NEGATIVE, POSITIVE
from supportpilot.rag.ingest import ingest_kb
from supportpilot.rag.retriever import retrieve


def _row(kind: str, query: str, top: str, score: float, grounded: bool, passed: bool) -> str:
    """One markdown table row."""
    return f"| {kind} | {query} | {top} | {score:.3f} | {grounded} | {'PASS' if passed else 'FAIL'} |"


def main() -> int:
    """Run calibration; exit non-zero if any positive is ungrounded or any negative is grounded."""
    ingest_kb(reset=True)
    settings = get_settings()
    rows: list[str] = []
    ok = True
    for query, expected in POSITIVE:
        res = retrieve(query)
        top = res.hits[0].chunk_id if res.hits else "-"
        passed = res.grounded and top in expected
        ok &= passed
        rows.append(_row("positive", query, top, res.best_score, res.grounded, passed))
    for query in NEGATIVE:
        res = retrieve(query)
        top = res.hits[0].chunk_id if res.hits else "-"
        passed = not res.grounded
        ok &= passed
        rows.append(_row("negative", query, top, res.best_score, res.grounded, passed))
    header = [
        "# Retrieval calibration",
        "",
        f"- Embedding backend: `{settings.EMBEDDING_BACKEND}` (offline hashing, 384-dim)",
        f"- MIN_RETRIEVAL_SCORE: `{settings.MIN_RETRIEVAL_SCORE}` (raised from spec default 0.12: at 0.12 "
        "'who won the football match' and 'can you recommend a good movie' were wrongly grounded)",
        "- Grounding gate: top score >= threshold AND lexical overlap between query and top hit",
        f"- Positives: {len(POSITIVE)}, negatives: {len(NEGATIVE)}",
        f"- Result: **{'ALL PASS' if ok else 'FAILURES'}**",
        "",
        "| kind | query | top hit | score | grounded | verdict |",
        "|---|---|---|---|---|---|",
    ]
    text = "\n".join(header + rows) + "\n"
    out = Path("reports")
    out.mkdir(exist_ok=True)
    (out / "calibration.md").write_text(text, encoding="utf-8")
    print(text)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
