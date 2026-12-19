from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.agents.personal_chief import (
    clear_messages,
    describe_session,
    get_messages,
    search_recipes,
    session_store,
)
from app.models.schemas import ChatRequest, SessionRenameRequest
from shared.identity import get_user_id
from shared.session_store import SessionOwnershipError

router = APIRouter()


def _require_owned_session(user_id: str, thread_id: str) -> dict:
    session = session_store.get_session(user_id, thread_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    return session


@router.post("/chat/stream")
async def chat_endpoint(
    request: ChatRequest, user_id: str = Depends(get_user_id)
):
    """流式对话"""
    try:
        session_store.record_message(user_id, request.thread_id, request.message)
    except SessionOwnershipError as exc:
        raise HTTPException(status_code=404, detail="会话不存在") from exc
    return StreamingResponse(
        search_recipes(
            request.message, request.image_url, request.thread_id, request.model
        ),
        media_type="text/event-stream"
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
    """获取历史消息"""
    _require_owned_session(user_id, thread_id)
    messages = get_messages(thread_id)
    return {"messages": messages}
