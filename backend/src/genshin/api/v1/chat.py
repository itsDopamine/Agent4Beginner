"""原神世界观 Agent 的流式对话与会话管理。

- POST /chat/stream：旧版协议，声明 text/event-stream 但只 yield 裸文本分片。
- POST /chat/stream/events：结构化 SSE（event + JSON data），包含思考增量、
  工具调用过程与正文增量，供前端展示考据过程。
"""

import json

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from genshin.agents.genshin_lore import (
    clear_messages,
    get_messages,
    stream_answer,
    stream_events,
)
from genshin.models.schemas import ChatRequest

router = APIRouter()


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/chat/stream")
async def chat_endpoint(request: ChatRequest):
    return StreamingResponse(
        stream_answer(request.message, request.image_url, request.thread_id, request.model),
        media_type="text/event-stream",
    )


@router.post("/chat/stream/events")
async def chat_events_endpoint(request: ChatRequest):
    def event_stream():
        for event, data in stream_events(
            request.message, request.image_url, request.thread_id, request.model
        ):
            yield _sse(event, data)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/chat/messages")
async def get_chat_messages(thread_id: str):
    return {"messages": get_messages(thread_id)}


@router.delete("/chat/messages")
async def clear_chat_messages(thread_id: str):
    clear_messages(thread_id)
    return {"success": True}
