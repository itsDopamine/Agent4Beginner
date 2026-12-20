"""应用工厂：集中身份/CORS/账号路由/静态托管的重复脚手架。

create_base_app 构造 FastAPI 并挂一次 IdentityMiddleware + CORS；
register_common_routes 挂 identity + auth；mount_frontend 挂静态资源 + SPA fallback。
"""

from __future__ import annotations

import os
from typing import Any

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from shared.auth import AccountStore, create_auth_router
from shared.common_logger import setup_logging
from shared.config import resolve_static_dir
from shared.identity import (
    IdentityMiddleware,
    add_cors_middleware,
    router as identity_router,
)


def create_base_app(
    title: str,
    description: str,
    version: str,
    *,
    account_store: AccountStore | None = None,
    with_middleware: bool = True,
) -> tuple[FastAPI, AccountStore]:
    """构造基础 FastAPI 应用，返回 (app, account_store)。

    with_middleware=False 用于独立调试时由调用方自行控制的场景（当前始终 True）。
    """
    setup_logging()
    app = FastAPI(title=title, description=description, version=version)
    store = account_store or AccountStore()
    if with_middleware:
        # 身份在内、CORS 在外：预检由 CORS 处理，普通请求先解析身份。
        app.add_middleware(IdentityMiddleware, account_store=store)
        add_cors_middleware(app)
    return app, store


def register_common_routes(app: FastAPI, account_store: AccountStore) -> None:
    """挂载身份与账号路由（所有模式共用，单应用只挂一次）。"""
    app.include_router(identity_router, prefix="/api/v1", tags=["身份"])
    app.include_router(
        create_auth_router(account_store), prefix="/api/v1", tags=["账号"]
    )


def mount_frontend(app: FastAPI, static_dir: str | None = None) -> None:
    """挂载前端静态资源 + SPA fallback（在 API 路由之后调用）。"""
    static_dir = static_dir or resolve_static_dir()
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
        return {"message": "Agent0 服务已上线~", "status": "ok"}


__all__ = ["create_base_app", "register_common_routes", "mount_frontend"]
