"""本地账号、登录会话 Cookie 与游客/旧数据迁移。

- 账号与会话 token 存在两个服务共用的 SQLite 库（`ACCOUNT_DB_PATH` 可覆盖），
  8001/8002 共用同一份账号数据。
- 密码使用 PBKDF2-HMAC-SHA256 加盐哈希；登录凭证是随机 token，数据库只存其
  SHA-256 摘要，浏览器侧保存 HttpOnly Cookie `agent0_session`。
- 未登录请求继续使用匿名 Cookie `agent0_uid` 作为游客身份，登录/注册时把该游客
  名下的会话合并进账号；首个注册账号还会一次性继承旧库中的全部历史会话。
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
import sqlite3
import time
import unicodedata
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterable

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from shared.session_store import claim_legacy_sessions, merge_guest_sessions

logger = logging.getLogger("shared.auth")

SESSION_COOKIE_NAME = "agent0_session"
DEFAULT_SESSION_TTL_SECONDS = 30 * 24 * 60 * 60  # 30 天
PASSWORD_ITERATIONS = 120_000
USERNAME_MIN_LENGTH = 2
USERNAME_MAX_LENGTH = 32
PASSWORD_MIN_LENGTH = 6
PASSWORD_MAX_LENGTH = 128

BACKEND_ROOT = Path(__file__).resolve().parents[2]


class AuthValidationError(ValueError):
    """用户名/密码格式不符合要求。"""


class UsernameTakenError(ValueError):
    """用户名已被占用。"""


class PasswordMismatchError(ValueError):
    """当前密码不正确。"""


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def cookie_secure() -> bool:
    return _env_bool("COOKIE_SECURE", False)


def session_ttl_seconds() -> int:
    raw = (os.getenv("AUTH_SESSION_TTL_SECONDS") or "").strip()
    if raw:
        try:
            value = int(raw)
            if value > 0:
                return value
        except ValueError:
            pass
    return DEFAULT_SESSION_TTL_SECONDS


def default_account_db_path() -> Path:
    raw = (os.getenv("ACCOUNT_DB_PATH") or "").strip()
    if raw:
        path = Path(raw).expanduser()
        return path if path.is_absolute() else (BACKEND_ROOT / path)
    return BACKEND_ROOT / "src" / "shared" / "db" / "accounts.db"


def default_session_db_paths() -> list[Path]:
    """统一会话库（单应用架构）；会话库路径由 shared.config 集中定义。

    保留返回列表是为了兼容 create_auth_router 的 db_paths_provider 接口与测试注入。
    """
    from shared.config import SESSION_DB_PATH

    return [Path(SESSION_DB_PATH)]


def now_ms() -> int:
    return int(time.time() * 1000)


def _normalize_username(username: str) -> tuple[str, str]:
    if not isinstance(username, str):
        raise AuthValidationError("用户名格式不正确")
    display = username.strip()
    if len(display) < USERNAME_MIN_LENGTH or len(display) > USERNAME_MAX_LENGTH:
        raise AuthValidationError(
            f"用户名长度需为 {USERNAME_MIN_LENGTH}-{USERNAME_MAX_LENGTH} 个字符"
        )
    if any(ch.isspace() or not ch.isprintable() for ch in display):
        raise AuthValidationError("用户名不能包含空白或控制字符")
    key = unicodedata.normalize("NFKC", display).casefold()
    return display, key


def _validate_password(password: str) -> str:
    if not isinstance(password, str):
        raise AuthValidationError("密码格式不正确")
    if len(password) < PASSWORD_MIN_LENGTH or len(password) > PASSWORD_MAX_LENGTH:
        raise AuthValidationError(
            f"密码长度需为 {PASSWORD_MIN_LENGTH}-{PASSWORD_MAX_LENGTH} 个字符"
        )
    if not password.strip():
        raise AuthValidationError("密码不能全为空白字符")
    return password


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )
    return (
        f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt.hex()}${digest.hex()}"
    )


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, iterations, salt_hex, digest_hex = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, int(iterations)
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


# 用于用户名不存在时的等时校验，避免通过响应耗时枚举账号。
_DUMMY_PASSWORD_HASH = hash_password("not-a-real-password")


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _public_account(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "username": row["username"],
        "created_at": row["created_at"],
    }


class AccountStore:
    """账户与登录会话的 SQLite 存储，可被多个进程共用。"""

    def __init__(self, db_path: str | Path | None = None):
        self.db_path = str(db_path or default_account_db_path())
        parent = Path(self.db_path).parent
        if str(parent) not in ("", "."):
            parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self):
        con = sqlite3.connect(self.db_path, timeout=5, isolation_level=None)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout=5000")
        try:
            yield con
        finally:
            con.close()

    @contextmanager
    def _transaction(self, con: sqlite3.Connection):
        con.execute("BEGIN IMMEDIATE")
        try:
            yield con
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise

    def _init_schema(self) -> None:
        with self._connect() as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS accounts (
                    id TEXT PRIMARY KEY,
                    username TEXT NOT NULL,
                    username_key TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    last_login_at INTEGER
                )
                """
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS account_sessions (
                    token_hash TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL
                )
                """
            )
            con.execute(
                "CREATE INDEX IF NOT EXISTS idx_account_sessions_account "
                "ON account_sessions(account_id)"
            )
            con.execute(
                "CREATE INDEX IF NOT EXISTS idx_account_sessions_expires "
                "ON account_sessions(expires_at)"
            )

    def register(self, username: str, password: str) -> tuple[dict[str, Any], bool]:
        """创建账号，返回 (账号信息, 是否为库里的首个账号)。"""
        display, key = _normalize_username(username)
        _validate_password(password)
        account_id = str(uuid.uuid4())
        password_hash = hash_password(password)
        now = now_ms()
        with self._connect() as con:
            with self._transaction(con):
                taken = con.execute(
                    "SELECT 1 FROM accounts WHERE username_key = ?", (key,)
                ).fetchone()
                if taken is not None:
                    raise UsernameTakenError("用户名已被占用")
                first = (
                    con.execute("SELECT COUNT(*) AS c FROM accounts").fetchone()["c"]
                    == 0
                )
                con.execute(
                    "INSERT INTO accounts "
                    "(id, username, username_key, password_hash, created_at, last_login_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (account_id, display, key, password_hash, now, now),
                )
        return {"id": account_id, "username": display, "created_at": now}, first

    def authenticate(self, username: str, password: str) -> dict[str, Any] | None:
        try:
            _, key = _normalize_username(username)
        except AuthValidationError:
            # 同样执行一次校验耗时，避免暴露用户名格式校验细节
            verify_password(str(password or ""), _DUMMY_PASSWORD_HASH)
            return None
        if not isinstance(password, str) or not password:
            verify_password("", _DUMMY_PASSWORD_HASH)
            return None
        with self._connect() as con:
            row = con.execute(
                "SELECT id, username, password_hash, created_at, last_login_at "
                "FROM accounts WHERE username_key = ?",
                (key,),
            ).fetchone()
            if row is None:
                verify_password(password, _DUMMY_PASSWORD_HASH)
                return None
            if not verify_password(password, row["password_hash"]):
                return None
            now = now_ms()
            con.execute(
                "UPDATE accounts SET last_login_at = ? WHERE id = ?",
                (now, row["id"]),
            )
            return _public_account(row)

    def create_session(self, account_id: str) -> tuple[str, int]:
        """签发登录 token，返回 (原始 token, Cookie 秒数)。"""
        token = secrets.token_urlsafe(32)
        token_hash = _hash_token(token)
        ttl = session_ttl_seconds()
        now = now_ms()
        with self._connect() as con:
            con.execute("DELETE FROM account_sessions WHERE expires_at <= ?", (now,))
            con.execute(
                "INSERT INTO account_sessions "
                "(token_hash, account_id, created_at, expires_at) "
                "VALUES (?, ?, ?, ?)",
                (token_hash, account_id, now, now + ttl * 1000),
            )
        return token, ttl

    def resolve_session(self, token: str | None) -> dict[str, Any] | None:
        if not token:
            return None
        token_hash = _hash_token(token)
        now = now_ms()
        with self._connect() as con:
            row = con.execute(
                "SELECT a.id, a.username, a.created_at, s.expires_at "
                "FROM account_sessions s JOIN accounts a ON a.id = s.account_id "
                "WHERE s.token_hash = ?",
                (token_hash,),
            ).fetchone()
            if row is None:
                return None
            if int(row["expires_at"]) <= now:
                con.execute(
                    "DELETE FROM account_sessions WHERE token_hash = ?", (token_hash,)
                )
                return None
            return _public_account(row)

    def revoke_session(self, token: str | None) -> None:
        if not token:
            return
        with self._connect() as con:
            con.execute(
                "DELETE FROM account_sessions WHERE token_hash = ?",
                (_hash_token(token),),
            )

    def rename(self, account_id: str, username: str) -> dict[str, Any]:
        """修改用户名，返回更新后的账号信息；格式/占用冲突抛出对应异常。"""
        display, key = _normalize_username(username)
        created_at = 0
        with self._connect() as con:
            with self._transaction(con):
                row = con.execute(
                    "SELECT username, username_key, password_hash, created_at "
                    "FROM accounts WHERE id = ?",
                    (account_id,),
                ).fetchone()
                if row is None:
                    raise AuthValidationError("账号不存在，请重新登录")
                # 大小写/归一化后与自身相同视为未改动，直接返回
                if row["username_key"] == key:
                    return _public_account(
                        {
                            "id": account_id,
                            "username": row["username"],
                            "created_at": row["created_at"],
                        }
                    )
                taken = con.execute(
                    "SELECT 1 FROM accounts WHERE username_key = ? AND id != ?",
                    (key, account_id),
                ).fetchone()
                if taken is not None:
                    raise UsernameTakenError("用户名已被占用")
                con.execute(
                    "UPDATE accounts SET username = ?, username_key = ? WHERE id = ?",
                    (display, key, account_id),
                )
                created_at = row["created_at"]
        return {
            "id": account_id,
            "username": display,
            "created_at": created_at,
        }

    def change_password(
        self, account_id: str, current_password: str, new_password: str
    ) -> None:
        """校验当前密码后更新密码哈希；当前登录 token 保持有效。"""
        _validate_password(new_password)
        with self._connect() as con:
            with self._transaction(con):
                row = con.execute(
                    "SELECT password_hash FROM accounts WHERE id = ?", (account_id,)
                ).fetchone()
                if row is None:
                    raise AuthValidationError("账号不存在，请重新登录")
                if not verify_password(str(current_password or ""), row["password_hash"]):
                    # 等时校验，避免通过响应耗时枚举账号
                    verify_password(str(current_password or ""), _DUMMY_PASSWORD_HASH)
                    raise PasswordMismatchError("当前密码不正确")
                con.execute(
                    "UPDATE accounts SET password_hash = ? WHERE id = ?",
                    (hash_password(new_password), account_id),
                )


class AuthCredentials(BaseModel):
    username: str = ""
    password: str = ""


class UsernameUpdate(BaseModel):
    username: str = ""


class PasswordUpdate(BaseModel):
    current_password: str = ""
    new_password: str = ""
    username: str = ""
    password: str = ""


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


def create_auth_router(
    account_store: AccountStore,
    *,
    db_paths_provider: Callable[[], Iterable[str | Path]] | None = None,
) -> APIRouter:
    """构建账号路由；db_paths_provider 供测试替换成临时会话库。"""
    router = APIRouter()
    provider = db_paths_provider or default_session_db_paths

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

    @router.get("/auth/me")
    async def auth_me(request: Request) -> dict[str, Any]:
        account = getattr(request.state, "account", None)
        return {"authenticated": account is not None, "user": account}

    def _require_account(request: Request) -> dict[str, Any]:
        account = getattr(request.state, "account", None)
        if account is None:
            raise HTTPException(status_code=401, detail="请先登录")
        return account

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
        account = account_store.authenticate(payload.username, payload.password)
        if account is None:
            raise HTTPException(status_code=401, detail="用户名或密码错误")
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
