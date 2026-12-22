"""统一编排服务：持有共享运行时，按模式构造/缓存 agent，准备请求。

- 单进程、单会话库、单 checkpointer：所有模式共用一个 thread_id，切换模式续接历史。
- 按模式持有 BaseMode 实例，实例内按 model 缓存 agent（见 agent/base.py）。
- HTTP 路由在 api/routes/chat.py；本模块只提供编排能力与 sse_frame 编码工具。
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

from fastapi import HTTPException

from app.agent import registry
from app.agent.base import BaseMode
from app.core.config import (
    DEFAULT_MODEL,
    MODEL_NAME_MAX_CHARS,
    MODELS_EXCLUDE,
    REQUESTABLE_MODELS,
    SESSION_DB_PATH,
)
from app.core.db import create_runtime
from app.core.schemas import ChatRequest

# 进程级共享运行时（单会话库）；所有模式共用同一 checkpointer。
_runtime = create_runtime(SESSION_DB_PATH)
_modes: dict[str, BaseMode] = {}

# 模型名允许的字符集：字母数字、点、横线、下划线。
_MODEL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def _get_mode(key: str) -> BaseMode:
    config, mode_cls = registry.get_spec(key)
    # setdefault 保证并发首请求下只有一个实例被发布，不返回不一致引用。
    return _modes.setdefault(config.key, mode_cls(config, _runtime))


def sse_frame(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def resolve_request_model(model: str | None) -> str:
    """校验客户端指定的模型名，返回最终使用的模型名。

    - 字符集与长度：挡住任意字符串（也挡住被当成 SQL/URL 片段的畸形模型名）；
    - 显式配置了 AGENT_REQUESTABLE_MODELS 时按白名单严格放行；
    - 未配置白名单时，拒绝不支持工具调用的模型（MODELS_EXCLUDE），
      否则 agent 会拿到一个调不了工具的模型，行为与预期不符。
    """
    name = (model or "").strip() or (DEFAULT_MODEL or "")
    if not name:
        raise HTTPException(status_code=500, detail="服务端未配置默认模型")
    if len(name) > MODEL_NAME_MAX_CHARS or not _MODEL_NAME_RE.match(name):
        raise HTTPException(status_code=422, detail="模型名不合法")
    if REQUESTABLE_MODELS:
        if name not in REQUESTABLE_MODELS:
            raise HTTPException(status_code=422, detail="不支持的模型")
    elif name.lower() in MODELS_EXCLUDE:
        raise HTTPException(status_code=422, detail="不支持的模型")
    return name


async def prepare_request(request: ChatRequest, user_id: str, mode: BaseMode) -> None:
    """记录用户消息 / regenerate 清理，供统一路由调用。

    会话库读写是同步 sqlite，放在线程池执行，不阻塞事件循环。
    """
    store = _runtime.session_store
    if request.regenerate:
        session = await asyncio.to_thread(store.get_session, user_id, request.thread_id)
        if not session:
            raise HTTPException(status_code=404, detail="会话不存在")
        await asyncio.to_thread(
            store.delete_answers_for_latest_turn, user_id, request.thread_id
        )
        return
    message = (request.message or "").strip()
    if not message:
        raise HTTPException(status_code=422, detail="消息不能为空")
    await asyncio.to_thread(
        store.record_message, user_id, request.thread_id, message, None, request.agent
    )


def get_mode_runtime(key: str) -> BaseMode:
    """供会话 CRUD 工厂查询/清理指定模式的历史。"""
    return _get_mode(key)


def runtime():
    return _runtime


__all__ = [
    "sse_frame", "get_mode_runtime", "runtime", "prepare_request", "resolve_request_model",
]
