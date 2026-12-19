"""身份解析中间件：登录账号优先，未登录时回退到匿名游客 Cookie。

- `agent0_session`：登录凭证 Cookie（由 `/api/v1/auth/login|register` 签发），
  中间件查账号库解析出账号，并把账号 id 作为统一 `user_id`。
- `agent0_uid`：游客身份 Cookie（历史兼容）；未登录时作为 `user_id`，同一 host
  的 8001/8002 共享。登录/注册时由账号路由把游客会话合并到账号。
"""

from __future__ import annotations

import logging
import os
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.datastructures import MutableHeaders

from shared.auth import AccountStore, SESSION_COOKIE_NAME

logger = logging.getLogger("shared.identity")

COOKIE_NAME = "agent0_uid"
COOKIE_MAX_AGE = 31536000  # 1 年
DEFAULT_CORS_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:8001",
    "http://127.0.0.1:8001",
    "http://localhost:8002",
    "http://127.0.0.1:8002",
]

router = APIRouter()


def get_cors_origins() -> list[str]:
    """允许的前端来源：优先 CORS_ORIGINS（逗号分隔），否则用本地开发默认值。"""
    raw = (os.getenv("CORS_ORIGINS") or "").strip()
    if not raw:
        return list(DEFAULT_CORS_ORIGINS)
    origins = [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]
    return origins or list(DEFAULT_CORS_ORIGINS)


def add_cors_middleware(app: Any) -> None:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_cors_origins(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


def normalize_user_id(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return str(uuid.UUID(value.strip()))
    except (ValueError, AttributeError):
        return None


def _parse_cookie(header: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for part in header.split(";"):
        name, sep, value = part.strip().partition("=")
        if sep and name.strip():
            result[name.strip()] = value.strip().strip('"')
    return result


class IdentityMiddleware:
    """解析登录账号/游客身份，并为缺少游客 Cookie 的请求补发一个。

    不在这里继承旧数据：旧数据由首个注册账号在注册时一次性继承。
    """

    def __init__(
        self,
        app: Any,
        *,
        account_store: AccountStore | None = None,
        cookie_secure: bool | None = None,
    ) -> None:
        self.app = app
        self.account_store = account_store
        if cookie_secure is None:
            cookie_secure = os.getenv("COOKIE_SECURE", "").strip().lower() in {
                "1",
                "true",
                "yes",
                "on",
            }
        self.cookie_secure = cookie_secure

    def _cookie_header(self, user_id: str) -> str:
        parts = [
            f"{COOKIE_NAME}={user_id}",
            "Path=/",
            "HttpOnly",
            "SameSite=Lax",
            f"Max-Age={COOKIE_MAX_AGE}",
        ]
        if self.cookie_secure:
            parts.append("Secure")
        return "; ".join(parts)

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        raw_cookie = ""
        for name, value in scope.get("headers") or []:
            if name.lower() == b"cookie":
                raw_cookie = value.decode("latin-1")
                break
        cookie_map = _parse_cookie(raw_cookie)

        guest_id = normalize_user_id(cookie_map.get(COOKIE_NAME))
        issue_cookie = False
        if guest_id is None:
            guest_id = str(uuid.uuid4())
            issue_cookie = True

        account = None
        token = cookie_map.get(SESSION_COOKIE_NAME)
        if token and self.account_store is not None:
            try:
                account = self.account_store.resolve_session(token)
            except Exception:
                logger.exception("解析登录会话失败")

        state = scope.setdefault("state", {})
        state["guest_user_id"] = guest_id
        state["account"] = account
        state["auth_token"] = token if account is not None else None
        state["user_id"] = account["id"] if account is not None else guest_id

        if not issue_cookie:
            await self.app(scope, receive, send)
            return

        cookie_header = self._cookie_header(guest_id)

        async def send_wrapper(message: dict[str, Any]) -> None:
            if message.get("type") == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.append("set-cookie", cookie_header)
            await send(message)

        await self.app(scope, receive, send_wrapper)


def get_user_id(request: Request) -> str:
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        raise HTTPException(status_code=401, detail="缺少身份标识，请刷新页面后重试")
    return user_id


@router.get("/identity")
async def identity(request: Request) -> dict[str, Any]:
    """建立游客 Cookie 并返回当前登录状态；前端启动时调用一次。"""
    account = getattr(request.state, "account", None)
    return {"ok": True, "authenticated": account is not None, "user": account}
