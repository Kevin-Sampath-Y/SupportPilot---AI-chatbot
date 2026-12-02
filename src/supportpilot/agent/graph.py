"""LangGraph assembly: START -> load_context -> guard_input -> understand -> handler -> ... -> END."""

import sqlite3
from functools import lru_cache
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from supportpilot.agent import nodes
from supportpilot.agent.state import AgentState
from supportpilot.config import get_settings

HANDLERS = [
    "handle_order_status",
    "handle_return",
    "handle_faq",
    "handle_complaint",
    "handle_human",
    "handle_out_of_scope",
    "handle_unclear",
]
PIPELINE = ["load_context", "guard_input", "understand"]
TAIL = ["maybe_escalate", "compose_reply", "guard_output", "persist_turn"]


def build_graph(checkpointer):  # noqa: ANN001, ANN201
    """Compile the support agent graph with the given checkpointer."""
    builder = StateGraph(AgentState)
    for name in [*PIPELINE, *HANDLERS, *TAIL]:
        builder.add_node(name, getattr(nodes, name))
    builder.add_edge(START, "load_context")
    builder.add_edge("load_context", "guard_input")
    builder.add_edge("guard_input", "understand")
    builder.add_conditional_edges("understand", nodes.route_by_intent, {h: h for h in HANDLERS})
    for handler in HANDLERS:
        builder.add_edge(handler, "maybe_escalate")
    builder.add_edge("maybe_escalate", "compose_reply")
    builder.add_edge("compose_reply", "guard_output")
    builder.add_edge("guard_output", "persist_turn")
    builder.add_edge("persist_turn", END)
    return builder.compile(checkpointer=checkpointer)


@lru_cache
def get_graph():  # noqa: ANN201
    """Graph with a SqliteSaver checkpointer at CHECKPOINT_DB_PATH (session memory)."""
    path = Path(get_settings().CHECKPOINT_DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    saver = SqliteSaver(sqlite3.connect(str(path), check_same_thread=False))
    saver.setup()
    return build_graph(saver)


def run_turn(session_id: str, message: str, fault: str | None = None) -> AgentState:
    """Run one conversational turn; memory is keyed by thread_id = session_id."""
    config = {"configurable": {"thread_id": session_id}}
    graph = get_graph()
    graph.invoke({"session_id": session_id, "user_message": message, "fault": fault}, config=config)
    return graph.get_state(config).values
