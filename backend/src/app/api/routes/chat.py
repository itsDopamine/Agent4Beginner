"""对话路由：流式对话 + 会话 CRUD。

- POST /chat/stream、/chat/stream/events：流式对话（按 mode.stream_kind 分发）。
- GET/PATCH/DELETE /chat/sessions、GET /chat/messages：会话管理。

流元数据（mode/prepare_request/sse_frame）来自 services.orchestrator；
本模块只做 HTTP 层编排，不含 agent 实现。
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.agent.base import STREAM_EVENTS
from app.api.deps import get_user_id
from app.core.config import CHAT_RATE_LIMIT, CHAT_RATE_WINDOW_SECONDS
from app.core.ratelimit import SlidingWindowLimiter
from app.core.schemas import ChatRequest, SessionRenameRequest, ThreadIdParam
from app.services import orchestrator

# 同一用户窗口内允许的对话流请求数，防止刷模型额度。
# 进程内限流：多进程部署需在网关层再加一层（见 AGENTS.md 已知限制）。
_chat_limiter = SlidingWindowLimiter(CHAT_RATE_LIMIT, CHAT_RATE_WINDOW_SECONDS)


async def _stream_response(
    request: ChatRequest, user_id: str, force_events: bool = False
) -> StreamingResponse:
    mode = orchestrator.get_mode_runtime(request.agent)
    # 模型名在这里收口校验：非法/未授权的模型直接 422，不进入流式回答。
    request.model = orchestrator.resolve_request_model(request.model)
    if not _chat_limiter.allow(user_id):
        raise HTTPException(status_code=429, detail="请求过于频繁，请稍后再试")
    # 必须 await：prepare_request 负责记录用户消息与 regenerate 清理，
    # 漏掉 await 会让消息不落库、归属校验失效。
    await orchestrator.prepare_request(request, user_id, mode)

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
        return await _stream_response(request, user_id)

    @router.post("/chat/stream/events")
    async def chat_stream_events(request: ChatRequest, user_id: str = Depends(get_user_id)):
        # 所有模式统一的结构化事件流端点：强制 SSE 输出。
        return await _stream_response(request, user_id, force_events=True)

    return router


def build_session_router(
    session_store: Any,
    *,
    describe_session: Callable[[str, str], dict[str, Any] | None],
    get_messages: Callable[[str, str], list[dict[str, Any]]],
    clear_messages: Callable[[str, str], None],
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
        limit: int | None = None,
        offset: int = 0,
        user_id: str = Depends(get_user_id),
    ):
        keyword = q.strip()
        # 回填与列表都是同步 sqlite，放线程池执行，不阻塞事件循环。
        await asyncio.to_thread(session_store.backfill, describe_session, user_id)
        if keyword:
            await asyncio.to_thread(
                session_store.backfill_messages, user_id, get_messages
            )
        if limit is not None:
            limit = max(0, min(int(limit), 200))
        offset = max(0, int(offset))
        sessions = await asyncio.to_thread(
            session_store.list_sessions, user_id, keyword or None, limit, offset
        )
        return {"sessions": sessions}

    @router.patch("/chat/sessions/{thread_id}")
    async def rename_chat_session(
        thread_id: ThreadIdParam,
        request: SessionRenameRequest,
        user_id: str = Depends(get_user_id),
    ):
        if not request.title.strip():
            raise HTTPException(status_code=422, detail="标题不能为空")
        await asyncio.to_thread(session_store.backfill, describe_session, user_id)
        session = await asyncio.to_thread(
            session_store.rename_session, user_id, thread_id, request.title
        )
        if not session:
            raise HTTPException(status_code=404, detail="会话不存在")
        return {"session": session}

    @router.delete("/chat/sessions/{thread_id}")
    async def delete_chat_session(
        thread_id: ThreadIdParam, user_id: str = Depends(get_user_id)
    ):
        await asyncio.to_thread(_require_owned, user_id, thread_id)
        await asyncio.to_thread(clear_messages, user_id, thread_id)
        await asyncio.to_thread(session_store.delete_session, user_id, thread_id)
        return {"success": True}

    @router.get("/chat/messages")
    async def get_chat_messages(
        thread_id: ThreadIdParam, user_id: str = Depends(get_user_id)
    ):
        await asyncio.to_thread(_require_owned, user_id, thread_id)
        messages = await asyncio.to_thread(get_messages, user_id, thread_id)
        return {"messages": messages}

    return router


__all__ = ["build_chat_router", "build_session_router"]
