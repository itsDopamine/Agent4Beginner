"""单应用入口（8001）：身份/账号/CORS/静态 + 统一 /api/v1 路由。

所有能力模式（general/chef/genshin）共用一个应用、一个会话库、一个 thread_id 空间。
启动：cd backend && uv run uvicorn server:app --port 8001 --reload
"""

from __future__ import annotations

from fastapi import APIRouter

from domains.chef import images as images_api
from domains.genshin import rag_status as rag_api
from shared import orchestrator
from shared.chat_routes import build_session_router
from shared.config import DEFAULT_MODEL
from shared.models_service import list_models
from shared.schemas import ModelOption
from shared.server import create_base_app, mount_frontend, register_common_routes
from shared.schemas import ChatRequest  # noqa: F401  确保 schema 加载

app, account_store = create_base_app(
    title="Agent0 API",
    description="单应用多能力 Agent 服务（通用/私厨/考据）",
    version="0.4.0",
)

# 1) 身份与账号（全应用一次）
register_common_routes(app, account_store)

# 2) 统一对话流（含 stream / stream/events 兼容别名）
app.include_router(orchestrator.build_chat_router(), prefix="/api/v1", tags=["对话"])

# 3) 会话 CRUD（统一历史读取：checkpoint 存所有模式消息，按 agent 标签区分）
_general_mode = orchestrator.get_mode_runtime("general")
session_router = build_session_router(
    orchestrator.runtime().session_store,
    describe_session=_general_mode.describe_session,
    get_messages=_general_mode.get_messages,
    clear_messages=_general_mode.clear_messages,
)
app.include_router(session_router, prefix="/api/v1", tags=["会话"])

# 4) 模型列表
_models_router = APIRouter()


@_models_router.get("/models", response_model=list[ModelOption])
async def models_endpoint(refresh: bool = False):
    return await list_models(refresh=refresh)


app.include_router(_models_router, prefix="/api/v1", tags=["模型列表"])

# 5) 领域能力路由：图片上传（私厨）、RAG 状态（考据）
app.include_router(images_api.router, prefix="/api/v1", tags=["图片上传"])
app.include_router(rag_api.router, prefix="/api/v1", tags=["知识库"])

# 6) 前端静态托管（必须在 API 路由之后）
mount_frontend(app)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("server:app", host="127.0.0.1", port=8001, reload=True)
