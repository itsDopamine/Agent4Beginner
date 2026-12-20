"""统一编排层：按模式构造/缓存 agent，执行流式并把事件编码为响应。

- 单进程、单会话库、单 checkpointer：所有模式共用一个 thread_id，切换模式续接历史。
- 按 (mode) 持有 BaseMode 实例，实例内按 model 缓存 agent（见 modes/base.py）。
- 按 mode.stream_kind 分发：text = 裸文本分片；events = 结构化 SSE event+data。
"""

from __future__ import annotations

import json
from typing import Any, AsyncIterator

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from modes import registry
from modes.base import STREAM_EVENTS, BaseMode
from shared.common_logger import logger
from shared.config import SESSION_DB_PATH
from shared.db import create_runtime
from shared.identity import get_user_id
from shared.schemas import ChatRequest
from shared.session_store import SessionOwnershipError

# 进程级共享运行时（单会话库）；所有模式共用同一 checkpointer。
_runtime = create_runtime(SESSION_DB_PATH)
_modes: dict[str, BaseMode] = {}


def _get_mode(key: str) -> BaseMode:
    config, mode_cls = registry.get_spec(key)
    if config.key not in _modes:
        _modes[config.key] = mode_cls(config, _runtime)
    return _modes[config.key]


def sse_frame(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def prepare_request(request: ChatRequest, user_id: str, mode: BaseMode) -> None:
    """记录用户消息 / regenerate 清理，供统一路由调用。"""
    if request.regenerate:
        session = _runtime.session_store.get_session(user_id, request.thread_id)
        if not session:
            raise HTTPException(status_code=404, detail="会话不存在")
        _runtime.session_store.delete_answers_for_latest_turn(user_id, request.thread_id)
        return
    message = (request.message or "").strip()
    if not message:
        raise HTTPException(status_code=422, detail="消息不能为空")
    try:
        _runtime.session_store.record_message(
            user_id, request.thread_id, message, agent=request.agent
        )
    except SessionOwnershipError as exc:
        raise HTTPException(status_code=404, detail="会话不存在") from exc


def build_chat_router() -> APIRouter:
    """构造统一对话路由（stream + 兼容别名 + 会话 CRUD）。"""
    router = APIRouter()

    async def _stream_response(request: ChatRequest, user_id: str, force_events: bool = False):
        mode = _get_mode(request.agent)
        await prepare_request(request, user_id, mode)

        async def gen() -> AsyncIterator[str]:
            if mode.config.stream_kind == STREAM_EVENTS or force_events:
                async for event, data in mode.stream(request, user_id):
                    yield sse_frame(event, data)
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

    @router.post("/chat/stream")
    async def chat_stream(request: ChatRequest, user_id: str = Depends(get_user_id)):
        return await _stream_response(request, user_id)

    @router.post("/chat/stream/events")
    async def chat_stream_events(request: ChatRequest, user_id: str = Depends(get_user_id)):
        # 兼容别名：强制 SSE 事件输出（历史前端 genshin 客户端使用）
        return await _stream_response(request, user_id, force_events=True)

    return router


def get_mode_runtime(key: str) -> BaseMode:
    """供会话 CRUD 工厂查询/清理指定模式的历史。"""
    return _get_mode(key)


def runtime():
    return _runtime


__all__ = ["build_chat_router", "sse_frame", "get_mode_runtime", "runtime", "prepare_request"]
