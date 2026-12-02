"""Chat endpoints. `chat` is a SYNC def: the agent calls this server's /v1 API over HTTP, and an async
handler making a blocking self-call would deadlock."""

import json
from collections.abc import Iterator

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from supportpilot.schemas import ChatMessage, ChatRequest, ChatResponse

router = APIRouter()


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> ChatResponse:
    """Run one agent turn."""
    from supportpilot.agent.service import get_chat_service

    return get_chat_service().handle(req)


@router.post("/chat/stream")
def chat_stream(req: ChatRequest) -> StreamingResponse:
    """Server-sent events: live tool progress, the validated reply word by word, then the full response."""
    from supportpilot.agent.service import get_chat_service

    def events() -> Iterator[str]:
        try:
            for event in get_chat_service().stream(req):
                yield f"data: {json.dumps(event, default=str)}\n\n"
        except Exception as exc:  # noqa: BLE001 - always end the stream with a terminal event
            yield f"data: {json.dumps({'type': 'error', 'error': type(exc).__name__})}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.get("/chat/{session_id}/history", response_model=list[ChatMessage])
def history(session_id: str) -> list[ChatMessage]:
    """Return the stored conversation for a session."""
    from supportpilot.agent.service import get_chat_service

    return get_chat_service().get_history(session_id)
