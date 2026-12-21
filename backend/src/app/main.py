"""单应用入口（8001）：身份/账号/CORS/静态 + 统一 /api/v1 路由。

所有能力模式（general/chef/genshin）共用一个应用、一个会话库、一个 thread_id 空间。
启动：cd backend && uv run python -m uvicorn app.main:app --port 8001 --reload

用 `python -m uvicorn` 而非 `uvicorn` 脚本，避开 .venv/Scripts/uvicorn.exe 内嵌旧
工作区绝对路径的坑（见项目记忆）。
"""

from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import identity as identity_api
from app.api.routes import images as images_api
from app.api.routes import models as models_api
from app.api.routes import rag as rag_api
from app.api.routes.auth import create_auth_router
from app.api.routes.chat import build_chat_router, build_session_router
from app.core.config import resolve_static_dir
from app.core.identity import IdentityMiddleware, add_cors_middleware
from app.core.logging import setup_logging
from app.services import orchestrator
from app.services.auth import AccountStore

# 应用工厂在 import 时创建一次（单应用）。
setup_logging()
account_store = AccountStore()
app = FastAPI(
    title="Agent API",
    description="单应用多能力 Agent 服务（通用/私厨/考据）",
    version="0.5.0",
)

# 身份在内、CORS 在外：预检由 CORS 处理，普通请求先解析身份。
app.add_middleware(IdentityMiddleware, account_store=account_store)
add_cors_middleware(app)

# 1) 身份与账号（全应用一次）
app.include_router(identity_api.router, prefix="/api/v1", tags=["身份"])
app.include_router(
    create_auth_router(account_store), prefix="/api/v1", tags=["账号"]
)

# 2) 统一对话流（含 stream / stream/events 兼容别名）
app.include_router(build_chat_router(), prefix="/api/v1", tags=["对话"])

# 3) 会话 CRUD（统一历史读取；checkpoint 存所有模式消息，按 agent 标签区分）
_general_mode = orchestrator.get_mode_runtime("general")
session_router = build_session_router(
    orchestrator.runtime().session_store,
    describe_session=_general_mode.describe_session,
    get_messages=_general_mode.get_messages,
    clear_messages=_general_mode.clear_messages,
)
app.include_router(session_router, prefix="/api/v1", tags=["会话"])

# 4) 模型列表
app.include_router(models_api.router, prefix="/api/v1", tags=["模型列表"])

# 5) 领域能力路由：图片上传（私厨）、RAG 状态（考据）
app.include_router(images_api.router, prefix="/api/v1", tags=["图片上传"])
app.include_router(rag_api.router, prefix="/api/v1", tags=["知识库"])

# 6) 前端静态托管（必须在 API 路由之后）
STATIC_DIR = resolve_static_dir()
if os.path.exists(STATIC_DIR):
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")


@app.get("/{path:path}", include_in_schema=False)
async def serve_frontend(path: str):
    if path.startswith("api/"):
        return JSONResponse({"error": "Not Found"}, status_code=404)
    file_path = os.path.join(STATIC_DIR, path)
    if os.path.isfile(file_path):
        return FileResponse(file_path)
    index_path = os.path.join(STATIC_DIR, "index.html")
    if os.path.exists(index_path):
        return FileResponse(index_path)
    return {"message": "服务已上线~", "status": "ok"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=8001, reload=True)
