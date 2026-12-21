"""身份路由：建立游客 Cookie 并返回当前登录状态。

身份解析中间件在 app/core/identity.py；本模块只挂 GET /identity 端点。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

router = APIRouter()


@router.get("/identity")
async def identity(request: Request) -> dict[str, Any]:
    """建立游客 Cookie 并返回当前登录状态；前端启动时调用一次。"""
    account = getattr(request.state, "account", None)
    return {"ok": True, "authenticated": account is not None, "user": account}


__all__ = ["router"]
