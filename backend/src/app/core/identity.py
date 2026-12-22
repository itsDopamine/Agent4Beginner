"""身份底座：登录账号/游客身份解析中间件 + CORS。

- `agent0_session`：登录凭证 Cookie，中间件查账号库解析出账号，把账号 id 作为 user_id。
- `agent0_uid`：游客身份 Cookie，未登录时作为 user_id。

路由（GET /identity）在 api/routes/identity.py；get_user_id 依赖在 api/deps.py。
本模块只放底座（中间件 + CORS），不挂路由。
"""

from __future__ import annotations

import logging
import os
import uuid
from typing import Any

from fastapi.middleware.cors import CORSMiddleware
from starlette.datastructures import MutableHeaders

from app.core.config import SESSION_COOKIE_NAME

logger = logging.getLogger("app.core.identity")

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


def get_cors_origins() -> list[str]:
    """允许的前端来源：优先 CORS_ORIGINS（逗号分隔），否则用本地开发默认值。"""
    raw = (os.getenv("CORS_ORIGINS") or "").strip()
    if not raw:
        return list(DEFAULT_CORS_ORIGINS)
    origins = [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]
    return origins or list(DEFAULT_CORS_ORIGINS)


def cors_allows_credentials(origins: list[str]) -> bool:
    """通配符来源不能与凭证并用。

    CORS_ORIGINS=* 时，Starlette 会把请求方任意 Origin 原样回显到
    Access-Control-Allow-Origin，同时带 allow-credentials: true——任意站点都能
    带着用户的 Cookie 调本应用的接口。命中通配符时直接关闭凭证。
    """
    return "*" not in origins


def add_cors_middleware(app: Any) -> None:
    origins = get_cors_origins()
    allow_credentials = cors_allows_credentials(origins)
    if not allow_credentials:
        logger.warning(
            "CORS_ORIGINS 含通配符 *，已关闭 allow-credentials（避免任意站点冒用 Cookie）"
        )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=allow_credentials,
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
        account_store: Any | None = None,
        cookie_secure: bool | None = None,
    ) -> None:
        self.app = app
        self.account_store = account_store
        if cookie_secure is None:
            cookie_secure = os.getenv("COOKIE_SECURE", "").strip().lower() in {
                "1", "true", "yes", "on"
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


__all__ = [
    "COOKIE_NAME",
    "IdentityMiddleware",
    "add_cors_middleware",
    "get_cors_origins",
    "normalize_user_id",
]
