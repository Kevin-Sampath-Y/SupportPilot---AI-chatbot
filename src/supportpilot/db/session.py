"""SQLAlchemy engine and session factory. SQLite for tests/offline, Postgres (Neon) for production."""

from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from supportpilot.config import get_settings


def normalise_url(url: str) -> str:
    """Accept Neon/Heroku style URLs (postgres:// or postgresql://) and pin the psycopg 3 driver."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url.removeprefix(prefix)
    return url


def is_postgres(url: str | None = None) -> bool:
    """True when the configured database is PostgreSQL."""
    return normalise_url(url or get_settings().DATABASE_URL).startswith("postgresql")


@lru_cache
def get_engine() -> Engine:
    """Create the engine once. Postgres: pre-ping + recycle so Neon scale-to-zero wake-ups do not break."""
    settings = get_settings()
    url = normalise_url(settings.DATABASE_URL)
    if url.startswith("sqlite"):
        if ":memory:" not in url:
            Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(url, connect_args={"check_same_thread": False})

        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _record) -> None:  # noqa: ANN001
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

        return engine
    return create_engine(
        url,
        pool_pre_ping=True,  # a suspended Neon compute drops idle connections; re-check before use
        pool_recycle=settings.DB_POOL_RECYCLE_S,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_POOL_SIZE,
        connect_args={"connect_timeout": 20},  # first query may have to wake the compute (~hundreds of ms)
    )


def SessionLocal() -> Session:  # noqa: N802 - mirrors the SQLAlchemy convention
    """Open a new session bound to the current engine."""
    return sessionmaker(bind=get_engine(), expire_on_commit=False)()


def get_session() -> Iterator[Session]:
    """FastAPI dependency yielding a session."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def init_db() -> None:
    """Create all tables if missing."""
    from supportpilot.db.models import Base

    engine = get_engine()
    Base.metadata.create_all(engine)
    _add_missing_columns(engine)


def _add_missing_columns(engine: Engine) -> None:
    """Tiny additive migration so a database created by an older release keeps working (SQLite and PostgreSQL)."""
    from sqlalchemy import inspect, text

    wanted = {"escalations": [("assigned_to", "VARCHAR")]}
    insp = inspect(engine)
    with engine.begin() as conn:
        for table, columns in wanted.items():
            have = {c["name"] for c in insp.get_columns(table)}
            for name, ddl in columns:
                if name not in have:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


def db_info() -> dict:
    """Backend name + server version for the health endpoint and UI badge (never the credentials)."""
    from sqlalchemy import text

    engine = get_engine()
    with engine.connect() as conn:
        version = conn.execute(text("select version()" if is_postgres() else "select sqlite_version()")).scalar()
    return {"backend": "postgresql" if is_postgres() else "sqlite", "version": str(version)[:60]}
