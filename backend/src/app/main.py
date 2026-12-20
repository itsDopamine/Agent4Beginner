import os

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from app.api.v1 import chat
from app.api.v1 import images
from app.api.v1 import models
from app.common.logger import setup_logging
from shared.auth import AccountStore, create_auth_router
from shared.identity import (
    IdentityMiddleware,
    add_cors_middleware,
    router as identity_router,
)

# 初始化日志配置
setup_logging()

app = FastAPI(
    title="Personal Chief API",
    description="私厨",
    version="0.4.0"
)

account_store = AccountStore()

# 1. 身份与跨域：CORS 按白名单配置并允许携带登录/游客 Cookie
app.add_middleware(IdentityMiddleware, account_store=account_store)
add_cors_middleware(app)

# 2.挂载路由
app.include_router(identity_router, prefix="/api/v1", tags=["身份"])
app.include_router(
    create_auth_router(account_store), prefix="/api/v1", tags=["账号"]
)
app.include_router(chat.router, prefix="/api/v1", tags=["对话"])
app.include_router(models.router, prefix="/api/v1", tags=["模型列表"])
app.include_router(images.router, prefix="/api/v1", tags=["图片上传"])

# 3.挂载前端资源
# 优先级：STATIC_DIR 环境变量 > 仓库根 frontend/out（Next 构建产物）> 旧的内置 static
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
static_candidates = [
    os.getenv("STATIC_DIR"),
    os.path.join(REPO_ROOT, "frontend", "out"),
    os.path.join(os.path.dirname(__file__), "static"),
]
static_dir = next((p for p in static_candidates if p and os.path.exists(p)), static_candidates[1])
if os.path.exists(static_dir):
    app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")

# 前端 fallback 路由 - 只处理非 API 请求
@app.get("/{path:path}", include_in_schema=False)
async def serve_frontend(path: str):
    # 排除 API 路径
    if path.startswith("api/"):
        from fastapi.responses import JSONResponse
        return JSONResponse({"error": "Not Found"}, status_code=404)
    # 如果请求的是静态文件，直接返回
    file_path = os.path.join(static_dir, path)
    if os.path.isfile(file_path):
        return FileResponse(file_path)
    # 否则返回 index.html（SPA fallback）
    index_path = os.path.join(static_dir, "index.html")
    if os.path.exists(index_path):
        return FileResponse(index_path)
    return {"message": "你的独家私厨上线了~", "status": "ok"}

if __name__ == "__main__":
    import uvicorn
    # 启动命令：python -m app.main
    uvicorn.run("app.main:app", host="127.0.0.1", port=8001, reload=True)
