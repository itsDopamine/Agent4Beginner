"""统一编排服务：持有共享运行时，按模式构造/缓存 agent，准备请求。

- 单进程、单会话库、单 checkpointer：所有模式共用一个 thread_id，切换模式续接历史。
- 按模式持有 BaseMode 实例，实例内按 model 缓存 agent（见 agent/base.py）。
- HTTP 路由在 api/routes/chat.py；本模块只提供编排能力与 sse_frame 编码工具。
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import HTTPException

from app.agent import registry
from app.agent.base import BaseMode
from app.core.config import SESSION_DB_PATH
from app.core.db import create_runtime
from app.core.schemas import ChatRequest
from app.core.session_store import SessionOwnershipError

# 进程级共享运行时（单会话库）；所有模式共用同一 checkpointer。
_runtime = create_runtime(SESSION_DB_PATH)
_modes: dict[str, BaseMode] = {}


def _get_mode(key: str) -> BaseMode:
    config, mode_cls = registry.get_spec(key)
    # setdefault 保证并发首请求下只有一个实例被发布，不返回不一致引用。
    return _modes.setdefault(config.key, mode_cls(config, _runtime))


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


def get_mode_runtime(key: str) -> BaseMode:
    """供会话 CRUD 工厂查询/清理指定模式的历史。"""
    return _get_mode(key)


def runtime():
    return _runtime


__all__ = ["sse_frame", "get_mode_runtime", "runtime", "prepare_request"]
