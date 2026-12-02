"""The v2 agent graph: a bounded tool-calling loop wrapped in deterministic guards.

START -> prepare -> llm_step <-> tool_step -> verify -> (repair -> llm_step) -> finish -> END
             \\__ (prompt injection) ______________________________________/
"""

import atexit
import sqlite3
import uuid
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from supportpilot.brain import nodes
from supportpilot.brain.state import BrainState
from supportpilot.config import get_settings
from supportpilot.db.session import is_postgres, normalise_url


def build_brain(checkpointer):  # noqa: ANN001, ANN201
    """Compile the agent graph with the given checkpointer."""
    g = StateGraph(BrainState)
    for name in ("prepare", "llm_step", "tool_step", "verify", "repair", "finish"):
        g.add_node(name, getattr(nodes, name))
    g.add_edge(START, "prepare")
    g.add_conditional_edges("prepare", nodes.route_after_prepare, {"llm_step": "llm_step", "finish": "finish"})
    g.add_conditional_edges("llm_step", nodes.route_after_llm, {"tool_step": "tool_step", "verify": "verify"})
    g.add_edge("tool_step", "llm_step")
    g.add_conditional_edges("verify", nodes.route_after_verify, {"repair": "repair", "finish": "finish"})
    g.add_edge("repair", "llm_step")
    g.add_edge("finish", END)
    return g.compile(checkpointer=checkpointer)


def _make_checkpointer():  # noqa: ANN202
    """Postgres checkpointer when the app database is Postgres (stateless servers); SQLite file otherwise."""
    settings = get_settings()
    if is_postgres() and settings.CHECKPOINT_BACKEND in {"auto", "postgres"}:
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        url = normalise_url(settings.DATABASE_URL).replace("postgresql+psycopg://", "postgresql://", 1)
        pool = ConnectionPool(
            url,
            min_size=1,
            max_size=settings.DB_POOL_SIZE,
            open=True,
            check=ConnectionPool.check_connection,
            max_idle=240,
            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        )
        atexit.register(pool.close)
        saver = PostgresSaver(pool)
        saver.setup()
        return saver
    path = Path(settings.CHECKPOINT_DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    saver = SqliteSaver(sqlite3.connect(str(path), check_same_thread=False))
    saver.setup()
    return saver


@lru_cache
def get_brain():  # noqa: ANN201
    """Process-wide compiled agent."""
    return build_brain(_make_checkpointer())


def _inputs(session_id: str, message: str, token: str | None, ui_action: dict | None, fault: str | None) -> dict:
    return {
        "session_id": session_id,
        "user_message": message,
        "token": token,
        "ui_action": ui_action,
        "fault": fault,
        "turn_key": uuid.uuid4().hex,
    }


def run_turn(
    session_id: str, message: str, token: str | None = None, ui_action: dict | None = None, fault: str | None = None
) -> dict:
    """Run one turn to completion and return the final state values."""
    config = {"configurable": {"thread_id": session_id}}
    brain = get_brain()
    brain.invoke(_inputs(session_id, message, token, ui_action, fault), config=config)
    return brain.get_state(config).values


def stream_turn(
    session_id: str, message: str, token: str | None = None, ui_action: dict | None = None, fault: str | None = None
) -> Iterator[dict]:
    """Yield live events ({'type': 'status'|'tool'}) and finally {'type': 'state', 'values': ...}."""
    config = {"configurable": {"thread_id": session_id}}
    brain = get_brain()
    for mode, chunk in brain.stream(
        _inputs(session_id, message, token, ui_action, fault), config=config, stream_mode=["custom"]
    ):
        if mode == "custom":
            yield chunk
    yield {"type": "state", "values": brain.get_state(config).values}
