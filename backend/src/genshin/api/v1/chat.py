"""原神世界观 Agent 的流式对话与会话管理。

- POST /chat/stream：旧版协议，声明 text/event-stream 但只 yield 裸文本分片。
- POST /chat/stream/events：结构化 SSE（event + JSON data），包含思考增量、
  工具调用过程与正文增量，供前端展示考据过程。
- 会话列表、重命名与删除由后端 chat_sessions 表统一管理，不依赖客户端端口/地址。
"""

import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from genshin.agents.genshin_lore import (
    clear_messages,
    describe_session,
    get_messages,
    session_store,
    stream_answer,
    stream_events,
)
from genshin.models.schemas import ChatRequest, SessionRenameRequest

router = APIRouter()


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/chat/stream")
async def chat_endpoint(request: ChatRequest):
    session_store.record_message(request.thread_id, request.message)
    return StreamingResponse(
        stream_answer(request.message, request.image_url, request.thread_id, request.model),
        media_type="text/event-stream",
    )


@router.post("/chat/stream/events")
async def chat_events_endpoint(request: ChatRequest):
    session_store.record_message(request.thread_id, request.message)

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


@router.get("/chat/sessions")
async def list_chat_sessions():
    """获取历史会话列表；首次查询会把旧 checkpoint 回填为会话摘要。"""
    session_store.backfill(describe_session)
    return {"sessions": session_store.list_sessions()}


@router.patch("/chat/sessions/{thread_id}")
async def rename_chat_session(thread_id: str, request: SessionRenameRequest):
    """重命名历史会话。"""
    if not request.title.strip():
        raise HTTPException(status_code=422, detail="标题不能为空")
    session_store.backfill(describe_session)
    session = session_store.rename_session(thread_id, request.title)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    return {"session": session}


@router.delete("/chat/sessions/{thread_id}")
async def delete_chat_session(thread_id: str):
    """删除历史会话及其 checkpoint。"""
    clear_messages(thread_id)
    session_store.delete_session(thread_id)
    return {"success": True}


@router.get("/chat/messages")
async def get_chat_messages(thread_id: str):
    return {"messages": get_messages(thread_id)}


@router.delete("/chat/messages")
async def clear_chat_messages(thread_id: str):
    """清空历史消息（同时移除会话摘要，兼容旧客户端调用）。"""
    clear_messages(thread_id)
    session_store.delete_session(thread_id)
    return {"success": True}
