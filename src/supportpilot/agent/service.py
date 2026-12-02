"""ChatService: runs a turn on the configured engine and maps the result to the public ChatResponse."""

import json
import time
from datetime import UTC, datetime
from functools import lru_cache

from supportpilot.agent import graph as legacy_graph
from supportpilot.brain import graph as brain_graph
from supportpilot.brain.llm import mode
from supportpilot.constants import Intent, Sentiment, Tool
from supportpilot.db.repository import SupportRepository
from supportpilot.db.session import SessionLocal
from supportpilot.schemas import ChatMessage, ChatRequest, ChatResponse, ToolCallRecord

_TOOL_ENUM = {t.value for t in Tool}


def _log(session_id: str, role: str, content: str, meta: dict | None = None) -> None:
    """Best-effort durable transcript (the chat must keep working if logging fails)."""
    try:
        with SessionLocal() as db:
            SupportRepository(db).log_message(session_id, role, content, meta)
    except Exception:  # noqa: BLE001
        pass


def _handoff_active(session_id: str, escalation_id: str | None) -> bool:
    """True when a human agent has picked up this session's escalation."""
    if not escalation_id:
        return False
    with SessionLocal() as db:
        esc = SupportRepository(db).get_escalation(escalation_id)
        return bool(esc and esc.status == "in_progress")


class ChatService:
    """Application service behind POST /chat, /chat/stream and GET /chat/{id}/history."""

    # ------------------------------------------------------------------ v1 rules engine
    def _handle_rules(self, req: ChatRequest) -> ChatResponse:
        start = time.perf_counter()
        state = legacy_graph.run_turn(req.session_id, req.message, req.fault)
        return ChatResponse(
            session_id=req.session_id,
            reply=state["reply"],
            intent=Intent(state["intent"]),
            confidence=state["confidence"],
            sentiment=Sentiment(state["sentiment"]),
            tools_called=[Tool(t) for t in state.get("tools_called", [])],
            tool_calls=[ToolCallRecord(**c) for c in state.get("tool_calls", [])],
            sources=state.get("sources", []),
            escalated=bool(state.get("escalated")),
            escalation_id=state.get("escalation_id"),
            ticket_id=state.get("ticket_id"),
            order_id=state.get("order_id"),
            failed_attempts=state.get("failed_attempts", 0),
            llm_used=bool(state.get("llm_used")),
            latency_ms=int((time.perf_counter() - start) * 1000),
            engine="rules",
        )

    # ------------------------------------------------------------------ v2 agent
    def _response_from_state(self, req: ChatRequest, state: dict, start: float) -> ChatResponse:
        records = state.get("tool_calls", [])
        known = [r for r in records if r["tool"] in _TOOL_ENUM]
        intents = state.get("intents", ["smalltalk"])
        focus = state.get("focus_orders") or [None]
        engine = state.get("engine", "demo")
        return ChatResponse(
            session_id=req.session_id,
            reply=state["reply"],
            intent=Intent(intents[0]),
            confidence=1.0 if state.get("fact_check") == "passed" else 0.6,
            sentiment=Sentiment(state.get("sentiment", "neutral")),
            tools_called=[Tool(r["tool"]) for r in known],
            tool_calls=[],
            sources=state.get("sources", []),
            escalated=bool(state.get("escalated")),
            escalation_id=state.get("escalation_id"),
            ticket_id=state.get("ticket_id"),
            order_id=focus[-1],
            failed_attempts=state.get("kb_failures", 0),
            llm_used=engine.startswith("gemini") and "->" not in engine,
            latency_ms=int((time.perf_counter() - start) * 1000),
            intents=intents,
            cards=state.get("cards", []),
            pending_action=state.get("pending_action"),
            engine=engine,
            model=state.get("model"),
            fact_check=state.get("fact_check"),
            verified=bool(state.get("verified")),
            customer_name=state.get("customer_name"),
        ).model_copy(
            update={
                "tool_calls": [
                    ToolCallRecord(tool=r["tool"], ok=r["ok"], args=r["args"], summary=r["summary"]) for r in known
                ]
            }
        )

    def _silent_handoff(self, req: ChatRequest) -> ChatResponse:
        _log(req.session_id, "user", req.message)
        return ChatResponse(
            session_id=req.session_id,
            reply="",
            intent=Intent.human_request,
            confidence=1.0,
            sentiment=Sentiment.neutral,
            tools_called=[],
            tool_calls=[],
            sources=[],
            escalated=True,
            failed_attempts=0,
            llm_used=False,
            latency_ms=0,
            engine="human",
            handoff_active=True,
        )

    def _brain_values(self, session_id: str) -> dict:
        return brain_graph.get_brain().get_state({"configurable": {"thread_id": session_id}}).values or {}

    def handle(self, req: ChatRequest) -> ChatResponse:
        """Run one turn and build the response."""
        if mode() == "rules":
            return self._handle_rules(req)
        start = time.perf_counter()
        if _handoff_active(req.session_id, self._brain_values(req.session_id).get("escalation_id")):
            return self._silent_handoff(req)
        state = brain_graph.run_turn(req.session_id, req.message, req.customer_token, req.action, req.fault)
        return self._finish(req, state, start)

    def _finish(self, req: ChatRequest, state: dict, start: float) -> ChatResponse:
        resp = self._response_from_state(req, state, start)
        shown = req.message if not req.action else f"[{req.action.get('decision', 'action')}] {req.message}"
        _log(req.session_id, "user", shown)
        _log(
            req.session_id,
            "assistant",
            resp.reply,
            {
                "intents": resp.intents,
                "sentiment": resp.sentiment.value,
                "engine": resp.engine,
                "model": resp.model,
                "tools": [r.model_dump() for r in resp.tool_calls],
                "fact_check": resp.fact_check,
                "escalation_id": resp.escalation_id,
                "ticket_id": resp.ticket_id,
                "latency_ms": resp.latency_ms,
            },
        )
        return resp

    def stream(self, req: ChatRequest):  # noqa: ANN201
        """Yield dict events: status/tool (live), token (validated reply, word by word) and final."""
        if mode() == "rules" or _handoff_active(
            req.session_id, self._brain_values(req.session_id).get("escalation_id")
        ):
            resp = self.handle(req)
            yield {"type": "final", "response": json.loads(resp.model_dump_json())}
            return
        start = time.perf_counter()
        state: dict = {}
        for event in brain_graph.stream_turn(req.session_id, req.message, req.customer_token, req.action, req.fault):
            if event["type"] == "state":
                state = event["values"]
            else:
                yield event
        resp = self._finish(req, state, start)
        words = resp.reply.split(" ")
        for i in range(0, len(words), 3):
            yield {"type": "token", "text": " ".join(words[i : i + 3]) + (" " if i + 3 < len(words) else "")}
        yield {"type": "final", "response": json.loads(resp.model_dump_json())}

    def get_history(self, session_id: str) -> list[ChatMessage]:
        """Stored conversation for a session (empty for an unknown session)."""
        with SessionLocal() as db:
            rows = SupportRepository(db).chat_history(session_id)
        out = []
        for m in rows:
            meta = json.loads(m.meta) if m.meta else {}
            out.append(
                ChatMessage(
                    role=m.role,
                    content=m.content,
                    timestamp=m.created_at.replace(tzinfo=UTC) if m.created_at.tzinfo is None else m.created_at,
                    author=meta.get("agent"),
                )
            )
        if out or mode() != "rules":
            return out
        values = legacy_graph.get_graph().get_state({"configurable": {"thread_id": session_id}}).values or {}
        return [
            ChatMessage(
                role=m["role"],
                content=m["content"],
                timestamp=datetime.fromisoformat(m.get("timestamp") or datetime.now(UTC).isoformat()),
            )
            for m in values.get("messages", [])
        ]


@lru_cache
def get_chat_service() -> ChatService:
    """Process-wide ChatService."""
    return ChatService()


def reset_caches() -> None:
    """Clear cached singletons (tests change env/paths)."""
    from supportpilot.rag.retriever import reset_store_cache

    legacy_graph.get_graph.cache_clear()
    brain_graph.get_brain.cache_clear()
    get_chat_service.cache_clear()
    reset_store_cache()
