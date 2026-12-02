"""Load kb/ into Chroma: python scripts/ingest_kb.py"""

from supportpilot.rag.ingest import ingest_kb


def main() -> None:
    """Ingest and print the chunk count."""
    print(f"ingested {ingest_kb(reset=True)} chunks")


if __name__ == "__main__":
    main()
