"""会话 CRUD 路由工厂：产出一会话内通用的 list/rename/delete/messages 端点。

消除两处 chat.py 的高度重复。会话归属仍由 user_id 校验；thread_id 已全局唯一，
模式身份体现在消息/摘要的 agent 标签上，不依赖 thread_id 前缀。
"""

from __future__ import annotations

from typing import Any, Callable, Optional

from fastapi import APIRouter, Depends, HTTPException

from shared.identity import get_user_id
from shared.schemas import SessionRenameRequest
from shared.session_store import SessionOwnershipError


def build_session_router(
    session_store: Any,
    *,
    describe_session: Callable[[str], dict[str, Any] | None],
    get_messages: Callable[[str], list[dict[str, Any]]],
    clear_messages: Callable[[str], None],
) -> APIRouter:
    """构造会话管理路由（不含 chat/stream 流端点，流由编排层单独挂）。"""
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


__all__ = ["build_session_router"]
