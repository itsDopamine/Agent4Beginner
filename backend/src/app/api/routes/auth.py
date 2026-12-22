"""账号路由：注册/登录/登出/me/改名/改密码。

路由工厂 create_auth_router 只挂 HTTP 端点；存储与校验逻辑在 services/auth.py。
db_paths_provider 供测试替换成临时会话库。
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from os import PathLike
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response

from app.core.config import (
    AUTH_LOGIN_IP_RATE_LIMIT,
    AUTH_LOGIN_RATE_LIMIT,
    AUTH_LOGIN_RATE_WINDOW_SECONDS,
    AUTH_REGISTER_RATE_LIMIT,
    AUTH_REGISTER_RATE_WINDOW_SECONDS,
    SESSION_COOKIE_NAME,
)
from app.core.ratelimit import SlidingWindowLimiter
from app.core.schemas import AuthCredentials, PasswordUpdate, UsernameUpdate
from app.core.session_store import claim_legacy_sessions, merge_guest_sessions
from app.services.auth import (
    AccountStore,
    AuthValidationError,
    PasswordMismatchError,
    UsernameTakenError,
    cookie_secure,
    default_session_db_paths,
)

logger = logging.getLogger("app.api.routes.auth")


def _client_ip(request: Request) -> str:
    """取客户端 IP（与图片上传一致：只信 uvicorn 认可的转发来源）。"""
    return request.client.host if request.client else "unknown"


def create_auth_router(
    account_store: AccountStore,
    *,
    db_paths_provider: Callable[[], Iterable[str | PathLike]] | None = None,
) -> APIRouter:
    """构建账号路由；db_paths_provider 供测试替换成临时会话库。"""
    router = APIRouter()
    provider = db_paths_provider or default_session_db_paths

    # 登录限流：账号维度只统计失败（成功不消耗额度），IP 维度统计全部尝试。
    login_failure_limiter = SlidingWindowLimiter(
        AUTH_LOGIN_RATE_LIMIT, AUTH_LOGIN_RATE_WINDOW_SECONDS
    )
    login_ip_limiter = SlidingWindowLimiter(
        AUTH_LOGIN_IP_RATE_LIMIT, AUTH_LOGIN_RATE_WINDOW_SECONDS
    )
    # 注册限流：同一 IP 窗口内只能注册有限次，防批量注册。
    register_limiter = SlidingWindowLimiter(
        AUTH_REGISTER_RATE_LIMIT, AUTH_REGISTER_RATE_WINDOW_SECONDS
    )

    def _session_db_paths() -> list[Path]:
        try:
            return [Path(path) for path in provider()]
        except Exception:
            logger.exception("读取会话库路径失败")
            return []

    def _claim_legacy(account_id: str) -> int:
        total = 0
        for path in _session_db_paths():
            try:
                total += claim_legacy_sessions(
                    path, account_id, include_anonymous=True
                )
            except Exception:
                logger.exception("继承旧会话失败: %s", path)
        return total

    def _merge_guest(guest_user_id: str | None, account_id: str) -> int:
        if not guest_user_id or guest_user_id == account_id:
            return 0
        total = 0
        for path in _session_db_paths():
            try:
                total += merge_guest_sessions(path, guest_user_id, account_id)
            except Exception:
                logger.exception("合并游客会话失败: %s", path)
        return total

    def _guest_id(request: Request) -> str | None:
        state = request.state
        return getattr(state, "guest_user_id", None) or getattr(
            state, "user_id", None
        )

    def _set_session_cookie(response: Response, token: str, ttl: int) -> None:
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=token,
            max_age=ttl,
            path="/",
            httponly=True,
            samesite="lax",
            secure=cookie_secure(),
        )

    def _clear_session_cookie(response: Response) -> None:
        response.delete_cookie(
            key=SESSION_COOKIE_NAME,
            path="/",
            httponly=True,
            samesite="lax",
            secure=cookie_secure(),
        )

    def _require_account(request: Request) -> dict[str, Any]:
        account = getattr(request.state, "account", None)
        if account is None:
            raise HTTPException(status_code=401, detail="请先登录")
        return account

    @router.get("/auth/me")
    async def auth_me(request: Request) -> dict[str, Any]:
        account = getattr(request.state, "account", None)
        return {"authenticated": account is not None, "user": account}

    @router.patch("/auth/me")
    async def auth_rename(
        payload: UsernameUpdate, request: Request
    ) -> dict[str, Any]:
        account = _require_account(request)
        try:
            user = account_store.rename(account["id"], payload.username)
        except AuthValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except UsernameTakenError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"authenticated": True, "user": user}

    @router.post("/auth/password")
    async def auth_change_password(
        payload: PasswordUpdate, request: Request
    ) -> dict[str, Any]:
        account = _require_account(request)
        try:
            account_store.change_password(
                account["id"], payload.current_password, payload.new_password
            )
        except (AuthValidationError, PasswordMismatchError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"ok": True}

    @router.post("/auth/register")
    async def auth_register(
        payload: AuthCredentials, request: Request, response: Response
    ) -> dict[str, Any]:
        if not register_limiter.allow(f"ip:{_client_ip(request)}"):
            raise HTTPException(status_code=429, detail="注册过于频繁，请稍后再试")
        try:
            account, first = account_store.register(payload.username, payload.password)
        except AuthValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except UsernameTakenError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        old_token = getattr(request.state, "auth_token", None)
        account_store.revoke_session(old_token)
        inherited = _claim_legacy(account["id"]) if first else 0
        merged = _merge_guest(_guest_id(request), account["id"])
        token, ttl = account_store.create_session(account["id"])
        _set_session_cookie(response, token, ttl)
        return {
            "authenticated": True,
            "user": account,
            "first_account": first,
            "inherited_sessions": inherited,
            "merged_sessions": merged,
        }

    @router.post("/auth/login")
    async def auth_login(
        payload: AuthCredentials, request: Request, response: Response
    ) -> dict[str, Any]:
        ip_key = f"ip:{_client_ip(request)}"
        if not login_ip_limiter.allow(ip_key):
            raise HTTPException(status_code=429, detail="登录尝试过于频繁，请稍后再试")
        account_key = f"user:{payload.username.strip().lower()}"
        # 账号维度只统计失败：锁定的正是"猜密码"这类行为，正常用户不会误伤。
        if login_failure_limiter.count(account_key) >= login_failure_limiter.limit:
            retry_after = int(login_failure_limiter.retry_after(account_key)) + 1
            raise HTTPException(
                status_code=429,
                detail=f"登录失败次数过多，请 {retry_after} 秒后再试",
                headers={"Retry-After": str(retry_after)},
            )
        account = account_store.authenticate(payload.username, payload.password)
        if account is None:
            login_failure_limiter.record_failure(account_key)
            raise HTTPException(status_code=401, detail="用户名或密码错误")
        login_failure_limiter.reset(account_key)
        old_token = getattr(request.state, "auth_token", None)
        account_store.revoke_session(old_token)
        merged = _merge_guest(_guest_id(request), account["id"])
        token, ttl = account_store.create_session(account["id"])
        _set_session_cookie(response, token, ttl)
        return {
            "authenticated": True,
            "user": account,
            "merged_sessions": merged,
        }

    @router.post("/auth/logout")
    async def auth_logout(request: Request, response: Response) -> dict[str, Any]:
        account_store.revoke_session(getattr(request.state, "auth_token", None))
        _clear_session_cookie(response)
        return {"ok": True, "authenticated": False}

    return router


__all__ = ["create_auth_router"]
