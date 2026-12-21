"""对话路由：流式对话 + 会话 CRUD。

- POST /chat/stream、/chat/stream/events：流式对话（按 mode.stream_kind 分发）。
- GET/PATCH/DELETE /chat/sessions、GET /chat/messages：会话管理。

流元数据（mode/prepare_request/sse_frame）来自 services.orchestrator；
本模块只做 HTTP 层编排，不含 agent 实现。
"""

from __future__ import annotations

from typing import Any, AsyncIterator, Callable, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.agent.base import STREAM_EVENTS
from app.api.deps import get_user_id
from app.core.schemas import ChatRequest, SessionRenameRequest
from app.services import orchestrator


def _stream_response(
    request: ChatRequest, user_id: str, force_events: bool = False
) -> StreamingResponse:
    mode = orchestrator.get_mode_runtime(request.agent)
    orchestrator.prepare_request(request, user_id, mode)

    async def gen() -> AsyncIterator[str]:
        if mode.config.stream_kind == STREAM_EVENTS or force_events:
            async for event, data in mode.stream(request, user_id):
                yield orchestrator.sse_frame(event, data)
        else:
            async for event, data in mode.stream(request, user_id):
                if event == "text":
                    yield data.get("delta", "")
                elif event == "error":
                    yield data.get("message", "")

    headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"} if (
        mode.config.stream_kind == STREAM_EVENTS or force_events
    ) else None
    return StreamingResponse(gen(), media_type="text/event-stream", headers=headers)


def build_chat_router() -> APIRouter:
    """构造统一对话流路由（stream + 兼容别名）。"""
    router = APIRouter()

    @router.post("/chat/stream")
    async def chat_stream(request: ChatRequest, user_id: str = Depends(get_user_id)):
        return _stream_response(request, user_id)

    @router.post("/chat/stream/events")
    async def chat_stream_events(request: ChatRequest, user_id: str = Depends(get_user_id)):
        # 所有模式统一的结构化事件流端点：强制 SSE 输出。
        return _stream_response(request, user_id, force_events=True)

    return router


def build_session_router(
    session_store: Any,
    *,
    describe_session: Callable[[str], dict[str, Any] | None],
    get_messages: Callable[[str], list[dict[str, Any]]],
    clear_messages: Callable[[str], None],
) -> APIRouter:
    """构造会话管理路由（不含 chat/stream 流端点）。"""
    router = APIRouter()

    def _require_owned(user_id: str, thread_id: str) -> dict:
        session = session_store.get_session(user_id, thread_id)
        if not session:
            raise HTTPException(status_code=404, detail="会话不存在")
        return session

    @router.get("/chat/sessions")
    async def list_chat_sessions(
        q: str = "",
        limit: Optional[int] = None,
        offset: int = 0,
        user_id: str = Depends(get_user_id),
    ):
        session_store.backfill(describe_session, user_id)
        keyword = q.strip()
        if keyword:
            session_store.backfill_messages(user_id, get_messages)
        if limit is not None:
            limit = max(0, min(int(limit), 200))
        offset = max(0, int(offset))
        return {
            "sessions": session_store.list_sessions(
                user_id, query=keyword or None, limit=limit, offset=offset
            )
        }

    @router.patch("/chat/sessions/{thread_id}")
    async def rename_chat_session(
        thread_id: str,
        request: SessionRenameRequest,
        user_id: str = Depends(get_user_id),
    ):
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
        _require_owned(user_id, thread_id)
        clear_messages(thread_id)
        session_store.delete_session(user_id, thread_id)
        return {"success": True}

    @router.get("/chat/messages")
    async def get_chat_messages(
        thread_id: str, user_id: str = Depends(get_user_id)
    ):
        _require_owned(user_id, thread_id)
        return {"messages": get_messages(thread_id)}

    return router


__all__ = ["build_chat_router", "build_session_router"]
