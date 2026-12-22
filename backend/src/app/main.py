"""单应用入口（8001）：身份/账号/CORS/静态 + 统一 /api/v1 路由。

所有能力模式（general/chef/genshin）共用一个应用、一个会话库、一个 thread_id 空间。
启动：cd backend && uv run python -m uvicorn app.main:app --port 8001 --reload

用 `python -m uvicorn` 而非 `uvicorn` 脚本，避开 .venv/Scripts/uvicorn.exe 内嵌旧
工作区绝对路径的坑（见项目记忆）。
"""

from __future__ import annotations

import os
import stat

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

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


class SPAStaticFiles(StaticFiles):
    """静态托管 + 单页应用回退。

    Starlette 1.10 的 StaticFiles(html=True) 对未命中路径会先返回 404.html，
    对目录路径会先 307 跳到带斜杠的 URL，两者都发生在抛异常之前，因此不能靠
    捕获 404 异常来做回退。这里先自行查文件：真实文件/目录 index 正常托管，
    其余非 API 路径直接回首页，未知 API 路径回 JSON 404。
    """

    def _lookup(self, path: str) -> tuple[str, os.stat_result | None]:
        try:
            return self.lookup_path(path)
        except (OSError, ValueError):
            return "", None

    async def get_response(self, path: str, scope):  # type: ignore[override]
        request_path = scope.get("path", "") or ""
        # 未知 API 路径：绝不让 404.html 抢先返回 HTML。
        if request_path.startswith("/api/"):
            return JSONResponse({"error": "Not Found"}, status_code=404)
        if scope.get("method") not in ("GET", "HEAD"):
            raise StarletteHTTPException(status_code=405, headers={"Allow": "GET, HEAD"})

        full_path, stat_result = self._lookup(path)
        if stat_result and stat.S_ISREG(stat_result.st_mode):
            return self.file_response(full_path, stat_result, scope)
        if stat_result and stat.S_ISDIR(stat_result.st_mode):
            index_path = os.path.join(path, "index.html")
            idx_full, idx_stat = self._lookup(index_path)
            if idx_stat and stat.S_ISREG(idx_stat.st_mode):
                return self.file_response(idx_full, idx_stat, scope)

        index_path = os.path.join(str(self.directory), "index.html")
        if os.path.isfile(index_path):
            return FileResponse(index_path)
        return JSONResponse({"message": "服务已上线~", "status": "ok"})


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
#    回调签名统一为 (user_id, thread_id)：checkpoint 用用户维度复合键，
#    会话 CRUD 只作用于当前用户自己的命名空间。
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

# 6) 前端静态托管（必须在 API 路由之后；挂到 / 会兜住其余路径）
STATIC_DIR = resolve_static_dir()
if os.path.exists(STATIC_DIR):
    app.mount("/", SPAStaticFiles(directory=STATIC_DIR, html=True), name="static")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=8001, reload=True)
