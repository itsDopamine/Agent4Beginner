"""原神世界观 Agent 的独立 FastAPI 服务（默认端口 8002）。

与私厨服务共用前端构建产物，但不依赖 app 包；两个服务可同时运行。
"""

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from genshin.api.v1 import chat, images, models, rag
from genshin.common.logger import setup_logging

setup_logging()

app = FastAPI(
    title="Genshin Lore API",
    description="原神世界观 Agent",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API 路由必须先注册，否则会被后面的静态挂载吞掉
app.include_router(chat.router, prefix="/api/v1", tags=["对话"])
app.include_router(models.router, prefix="/api/v1", tags=["模型列表"])
app.include_router(images.router, prefix="/api/v1", tags=["图片上传"])
app.include_router(rag.router, prefix="/api/v1", tags=["知识库"])

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
static_candidates = [
    os.getenv("STATIC_DIR"),
    os.path.join(REPO_ROOT, "frontend", "out"),
    os.path.join(os.path.dirname(__file__), "static"),
]
static_dir = next((p for p in static_candidates if p and os.path.exists(p)), static_candidates[1])
if os.path.exists(static_dir):
    app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")


@app.get("/{path:path}", include_in_schema=False)
async def serve_frontend(path: str):
    if path.startswith("api/"):
        return JSONResponse({"error": "Not Found"}, status_code=404)
    file_path = os.path.join(static_dir, path)
    if os.path.isfile(file_path):
        return FileResponse(file_path)
    index_path = os.path.join(static_dir, "index.html")
    if os.path.exists(index_path):
        return FileResponse(index_path)
    return {"message": "提瓦特考据助手上线了~", "status": "ok"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("genshin.main:app", host="127.0.0.1", port=8002, reload=True)
