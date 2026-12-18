from fastapi import APIRouter, HTTPException
from app.models.schemas import ChatRequest, SessionRenameRequest
from app.agents.personal_chief import (
    clear_messages,
    describe_session,
    get_messages,
    search_recipes,
    session_store,
)
from fastapi.responses import StreamingResponse

router = APIRouter()


@router.post("/chat/stream")
async def chat_endpoint(request: ChatRequest):
    """流式对话"""
    session_store.record_message(request.thread_id, request.message)
    return StreamingResponse(
        search_recipes(
            request.message, request.image_url, request.thread_id, request.model
        ),
        media_type="text/event-stream"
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
    """获取历史消息"""
    messages = get_messages(thread_id)
    return {"messages": messages}


@router.delete("/chat/messages")
async def clear_chat_messages(thread_id: str):
    """清空历史消息（同时移除会话摘要，兼容旧客户端调用）。"""
    clear_messages(thread_id)
    session_store.delete_session(thread_id)
    return {"success": True}
