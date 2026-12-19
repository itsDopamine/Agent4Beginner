"""匿名身份（HttpOnly Cookie）与跨域配置辅助。

同一浏览器的不同端口共享同一 host 的 Cookie，因此 8001/8002 两个服务天然共用
一个不透明随机用户标识；它只用于会话隔离，不是登录凭证。
"""

from __future__ import annotations

import logging
import os
import uuid
from typing import Any, Callable

from fastapi import APIRouter, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.datastructures import MutableHeaders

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
    """读取/签发匿名身份 Cookie，并在首次有效请求时继承旧数据。

    `claim_legacy` 接收当前 user_id，由各服务传入自己的会话存储方法；每个进程
    只成功调用一次。
    """

    def __init__(
        self,
        app: Any,
        *,
        claim_legacy: Callable[[str], Any] | None = None,
        cookie_secure: bool | None = None,
    ) -> None:
        self.app = app
        self.claim_legacy = claim_legacy
        if cookie_secure is None:
            cookie_secure = os.getenv("COOKIE_SECURE", "").strip().lower() in {
                "1",
                "true",
                "yes",
                "on",
            }
        self.cookie_secure = cookie_secure
        self._legacy_claimed = False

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
        user_id = normalize_user_id(cookie_map.get(COOKIE_NAME))
        issue_cookie = False
        if user_id is None:
            user_id = str(uuid.uuid4())
            issue_cookie = True

        state = scope.setdefault("state", {})
        state["user_id"] = user_id

        if self.claim_legacy is not None and not self._legacy_claimed:
            try:
                claimed = self.claim_legacy(user_id)
                self._legacy_claimed = True
                if claimed:
                    logger.info("旧对话数据已继承给首个访问用户: %s 个会话", claimed)
            except Exception:
                logger.exception("继承旧对话数据失败")

        if not issue_cookie:
            await self.app(scope, receive, send)
            return

        cookie_header = self._cookie_header(user_id)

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
    """建立匿名身份 Cookie；前端启动时先调用一次。"""
    return {"ok": True}
