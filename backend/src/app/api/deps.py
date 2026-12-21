"""API 公共依赖：从请求状态取当前 user_id。

所有需要身份的路由统一 Depends(get_user_id)，身份由 IdentityMiddleware 在
请求入口写入 request.state（账号 id 优先，游客 UUID 回退）。
"""

from __future__ import annotations

from fastapi import HTTPException, Request


def get_user_id(request: Request) -> str:
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        raise HTTPException(status_code=401, detail="缺少身份标识，请刷新页面后重试")
    return user_id


__all__ = ["get_user_id"]
