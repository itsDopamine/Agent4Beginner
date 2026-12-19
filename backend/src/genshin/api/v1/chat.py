"""原神世界观 Agent 的流式对话与会话管理。

- POST /chat/stream：旧版协议，声明 text/event-stream 但只 yield 裸文本分片。
- POST /chat/stream/events：结构化 SSE（event + JSON data），包含思考增量、
  工具调用过程与正文增量，供前端展示考据过程；支持 regenerate 重新生成。
- 会话列表、重命名与删除由后端 chat_sessions 表统一管理，按匿名 Cookie 用户隔离。
"""

from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from genshin.agents.genshin_lore import (
    clear_messages,
    describe_session,
    get_messages,
    reset_tail_for_regenerate,
    session_store,
    stream_answer,
    stream_events,
)
from genshin.models.schemas import ChatRequest, SessionRenameRequest
from shared.identity import get_user_id
from shared.session_store import SessionOwnershipError

router = APIRouter()


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _require_owned_session(user_id: str, thread_id: str) -> dict:
    session = session_store.get_session(user_id, thread_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    return session


async def _prepare_request(request: ChatRequest, user_id: str) -> None:
    """校验归属与请求参数；正常发送记录用户消息，重新生成清理上一轮助手消息。"""
    if request.regenerate:
        _require_owned_session(user_id, request.thread_id)
        try:
            await reset_tail_for_regenerate(request.thread_id, request.model)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        session_store.delete_answers_for_latest_turn(user_id, request.thread_id)
        return
    message = (request.message or "").strip()
    if not message:
        raise HTTPException(status_code=422, detail="消息不能为空")
    try:
        session_store.record_message(user_id, request.thread_id, message)
    except SessionOwnershipError as exc:
        raise HTTPException(status_code=404, detail="会话不存在") from exc


@router.post("/chat/stream")
async def chat_endpoint(
    request: ChatRequest, user_id: str = Depends(get_user_id)
):
    await _prepare_request(request, user_id)
    prompt = None if request.regenerate else request.message.strip()

    async def text_stream():
        async for chunk in stream_answer(
            user_id,
            prompt,
            request.thread_id,
            request.model,
            regenerate=request.regenerate,
        ):
            yield chunk

    return StreamingResponse(text_stream(), media_type="text/event-stream")


@router.post("/chat/stream/events")
async def chat_events_endpoint(
    request: ChatRequest, user_id: str = Depends(get_user_id)
):
    await _prepare_request(request, user_id)
    prompt = None if request.regenerate else request.message.strip()

    async def event_stream():
        async for event, data in stream_events(
            user_id,
            prompt,
            request.thread_id,
            request.model,
            regenerate=request.regenerate,
        ):
            yield _sse(event, data)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/chat/sessions")
async def list_chat_sessions(
    q: str = "",
    limit: Optional[int] = None,
    offset: int = 0,
    user_id: str = Depends(get_user_id),
):
    """获取历史会话列表；支持按标题/预览/消息正文搜索与分页。"""
    session_store.backfill(describe_session, user_id)
    keyword = q.strip()
    if keyword:
        session_store.backfill_messages(user_id, get_messages)
    if limit is not None:
        limit = max(0, min(int(limit), 200))
    offset = max(0, int(offset))
    return {
        "sessions": session_store.list_sessions(
            user_id,
            query=keyword or None,
            limit=limit,
            offset=offset,
        )
    }


@router.patch("/chat/sessions/{thread_id}")
async def rename_chat_session(
    thread_id: str,
    request: SessionRenameRequest,
    user_id: str = Depends(get_user_id),
):
    """重命名历史会话。"""
    if not request.title.strip():
        raise HTTPException(status_code=422, detail="标题不能为空")
    session_store.backfill(describe_session, user_id)
    session = session_store.rename_session(user_id, thread_id, request.title)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    return {"session": session}


@router.delete("/chat/sessions/{thread_id}")
async def delete_chat_session(
    thread_id: str, user_id: str = Depends(get_user_id)
):
    """删除历史会话及其 checkpoint、消息索引与滚动摘要。"""
    _require_owned_session(user_id, thread_id)
    clear_messages(thread_id)
    session_store.delete_session(user_id, thread_id)
    return {"success": True}


@router.get("/chat/messages")
async def get_chat_messages(
    thread_id: str, user_id: str = Depends(get_user_id)
):
    _require_owned_session(user_id, thread_id)
    return {"messages": get_messages(thread_id)}
