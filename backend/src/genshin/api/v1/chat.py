"""原神世界观 Agent 的流式对话与会话管理。

流式协议与私厨服务一致：media_type 声明 text/event-stream，但 yield 裸文本分片，
前端按字节拼接，不解析 data: 帧。
"""

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from genshin.agents.genshin_lore import clear_messages, get_messages, stream_answer
from genshin.models.schemas import ChatRequest

router = APIRouter()


@router.post("/chat/stream")
async def chat_endpoint(request: ChatRequest):
    return StreamingResponse(
        stream_answer(request.message, request.image_url, request.thread_id, request.model),
        media_type="text/event-stream",
    )


@router.get("/chat/messages")
async def get_chat_messages(thread_id: str):
    return {"messages": get_messages(thread_id)}


@router.delete("/chat/messages")
async def clear_chat_messages(thread_id: str):
    clear_messages(thread_id)
    return {"success": True}
