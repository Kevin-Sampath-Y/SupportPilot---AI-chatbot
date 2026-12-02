"""Create the schema and seed synthetic data: python scripts/seed_db.py"""

from supportpilot.config import get_settings
from supportpilot.db.seed import seed_database
from supportpilot.db.session import SessionLocal, init_db


def main() -> None:
    """Seed the database and print row counts."""
    init_db()
    with SessionLocal() as session:
        counts = seed_database(session, seed=get_settings().SEED, reset=True)
    print(f"customers={counts['customers']}, orders={counts['orders']}, items={counts['items']}")


if __name__ == "__main__":
    main()
