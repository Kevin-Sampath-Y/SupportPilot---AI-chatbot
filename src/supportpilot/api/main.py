"""FastAPI application factory. Run: uvicorn supportpilot.api.main:app --port 8000"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from supportpilot import __version__
from supportpilot.api.errors import register_error_handlers
from supportpilot.api.routers import agents, auth, chat, console, customers, escalations, health, orders, tickets
from supportpilot.db.session import init_db
from supportpilot.logging_setup import configure_logging


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Create tables on startup."""
    configure_logging()
    init_db()
    from supportpilot.db.seed import ensure_demo_agents
    from supportpilot.db.session import SessionLocal

    with SessionLocal() as session:  # demo staff accounts exist from the first start (never in prod)
        ensure_demo_agents(session)
    yield


def create_app() -> FastAPI:
    """Build the app with the support API (/v1) and the chat router."""
    app = FastAPI(title="SupportPilot", version=__version__, lifespan=lifespan)
    register_error_handlers(app)
    for module in (health, orders, tickets, escalations, auth, agents, customers, console, chat):
        app.include_router(module.router)
    return app


app = create_app()
