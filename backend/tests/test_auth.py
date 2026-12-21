"""本地账号、登录会话与游客/旧数据迁移测试。"""

from __future__ import annotations

import sqlite3
import unittest
import uuid

from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient

from app.api.deps import get_user_id
from app.api.routes.auth import create_auth_router
from app.api.routes.identity import router as identity_router
from app.core.config import SESSION_COOKIE_NAME
from app.core.identity import (
    COOKIE_NAME,
    IdentityMiddleware,
    add_cors_middleware,
)
from app.core.session_store import SessionStore
from app.services.auth import AccountStore
from tests.helpers import TempDirMixin


def _build_app(account_store, store, db_paths):
    app = FastAPI()
    app.add_middleware(
        IdentityMiddleware, account_store=account_store, cookie_secure=False
    )
    add_cors_middleware(app)
    app.include_router(identity_router, prefix="/api/v1")
    app.include_router(
        create_auth_router(account_store, db_paths_provider=lambda: db_paths),
        prefix="/api/v1",
    )

    @app.get("/whoami")
    async def whoami(request: Request, user_id: str = Depends(get_user_id)):
        account = getattr(request.state, "account", None)
        return {"user_id": user_id, "account": account}

    @app.get("/sessions")
    async def sessions(user_id: str = Depends(get_user_id)):
        return {"sessions": store.list_sessions(user_id)}

    return app


class AccountStoreTests(TempDirMixin, unittest.TestCase):
    def setUp(self):
        self.store = AccountStore(self.make_temp_dir() / "accounts.db")

    def test_register_authenticate_and_hash(self):
        account, first = self.store.register("Alice", "secret123")
        self.assertTrue(first)
        self.assertEqual(account["username"], "Alice")
        self.assertEqual(str(uuid.UUID(account["id"])), account["id"])
        con = sqlite3.connect(self.store.db_path)
        password_hash = con.execute(
            "SELECT password_hash FROM accounts WHERE id = ?", (account["id"],)
        ).fetchone()[0]
        con.close()
        self.assertNotIn("secret123", password_hash)
        self.assertTrue(password_hash.startswith("pbkdf2_sha256$"))

        # 用户名大小写不敏感，登录接受不同大小写
        self.assertIsNotNone(self.store.authenticate("alice", "secret123"))
        self.assertIsNotNone(self.store.authenticate(" ALICE ", "secret123"))
        self.assertIsNone(self.store.authenticate("Alice", "wrong-pass"))
        self.assertIsNone(self.store.authenticate("nobody", "secret123"))

        with self.assertRaises(Exception) as ctx:
            self.store.register("alice", "another123")
        self.assertIn("已被占用", str(ctx.exception))
        second, first_again = self.store.register("Bob", "secret456")
        self.assertFalse(first_again)
        self.assertNotEqual(second["id"], account["id"])

    def test_validation(self):
        for username, password in [
            ("a", "secret123"),
            ("a" * 33, "secret123"),
            ("has space", "secret123"),
            ("okname", "12345"),
            ("okname", "x" * 129),
            ("okname", "      "),
        ]:
            with self.subTest(username=username, password=password):
                with self.assertRaises(ValueError):
                    self.store.register(username, password)

    def test_session_lifecycle(self):
        account, _ = self.store.register("Alice", "secret123")
        token, ttl = self.store.create_session(account["id"])
        self.assertGreater(ttl, 0)
        resolved = self.store.resolve_session(token)
        self.assertEqual(resolved["id"], account["id"])
        self.assertIsNone(self.store.resolve_session("bad-token"))
        self.store.revoke_session(token)
        self.assertIsNone(self.store.resolve_session(token))

    def test_expired_session_is_rejected(self):
        account, _ = self.store.register("Alice", "secret123")
        token, _ = self.store.create_session(account["id"])
        con = sqlite3.connect(self.store.db_path)
        con.execute("UPDATE account_sessions SET expires_at = 0")
        con.commit()
        con.close()
        self.assertIsNone(self.store.resolve_session(token))

    def test_rename_and_change_password(self):
        account, _ = self.store.register("Alice", "secret123")
        account_id = account["id"]

        # 大小写不敏感改名；与自身归一相同视为未改动
        renamed = self.store.rename(account_id, "ALICE")
        self.assertEqual(renamed["username"], "Alice")
        self.assertIsNotNone(self.store.authenticate("alice", "secret123"))

        # 占用冲突
        self.store.register("Bob", "secret456")
        with self.assertRaises(ValueError) as ctx:
            self.store.rename(account_id, "bob")
        self.assertIn("已被占用", str(ctx.exception))

        # 格式校验
        with self.assertRaises(ValueError):
            self.store.rename(account_id, "a")

        # 改密码：当前密码错误不更新，正确才生效
        with self.assertRaises(ValueError) as ctx:
            self.store.change_password(account_id, "wrong", "newsecret")
        self.assertIn("当前密码不正确", str(ctx.exception))
        self.assertIsNone(self.store.authenticate("Alice", "newsecret"))
        self.store.change_password(account_id, "secret123", "newsecret")
        self.assertIsNone(self.store.authenticate("Alice", "secret123"))
        self.assertIsNotNone(self.store.authenticate("Alice", "newsecret"))

        # 改密码不改变账号 id 与注册时间
        self.assertEqual(self.store.authenticate("Alice", "newsecret")["id"], account_id)


class AuthFlowTests(TempDirMixin, unittest.TestCase):
    def setUp(self):
        self.account_db = self.make_temp_dir() / "accounts.db"
        self.session_db = self.make_temp_dir() / "chat.db"
        self.account_store = AccountStore(self.account_db)
        self.store = SessionStore(self.session_db)
        self.app = _build_app(
            self.account_store, self.store, [str(self.session_db)]
        )
        self.client = TestClient(self.app)

    def test_guest_then_register_merges_and_cookie_attributes(self):
        whoami = self.client.get("/whoami")
        guest_uid = whoami.json()["user_id"]
        self.assertIsNone(whoami.json()["account"])
        self.store.record_message(guest_uid, "guest-thread", "游客会话")

        response = self.client.post(
            "/api/v1/auth/register",
            json={"username": "Alice", "password": "secret123"},
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        account_id = body["user"]["id"]
        self.assertEqual(body["user"]["username"], "Alice")
        self.assertTrue(body["first_account"])

        set_cookie = response.headers["set-cookie"]
        self.assertIn(f"{SESSION_COOKIE_NAME}=", set_cookie)
        self.assertIn("HttpOnly", set_cookie)
        self.assertIn("Path=/", set_cookie)
        self.assertIn("samesite=lax", set_cookie.lower())
        self.assertIn("Max-Age=", set_cookie)

        # 登录后 user_id 统一为账号 id，游客会话已合并到账号
        me = self.client.get("/api/v1/auth/me")
        self.assertEqual(me.json()["authenticated"], True)
        self.assertEqual(me.json()["user"]["id"], account_id)
        sessions = self.client.get("/sessions").json()["sessions"]
        self.assertEqual(
            [session["thread_id"] for session in sessions], ["guest-thread"]
        )

    def test_same_account_on_another_client_sees_bound_data(self):
        guest_a = str(uuid.uuid4())
        self.store.record_message(guest_a, "thread-a", "A 游客会话")
        client_a = TestClient(self.app)
        client_a.cookies.set(COOKIE_NAME, guest_a)
        account_resp = client_a.post(
            "/api/v1/auth/register",
            json={"username": "Alice", "password": "secret123"},
        )
        account_id = account_resp.json()["user"]["id"]

        # 另一个浏览器/设备没有游客 Cookie，直接登录同一账号也能拿到绑定数据
        client_b = TestClient(self.app)
        login = client_b.post(
            "/api/v1/auth/login",
            json={"username": "alice", "password": "secret123"},
        )
        self.assertEqual(login.status_code, 200)
        self.assertEqual(login.json()["user"]["id"], account_id)
        sessions = client_b.get("/sessions").json()["sessions"]
        self.assertEqual([s["thread_id"] for s in sessions], ["thread-a"])
        self.assertEqual(client_b.get("/whoami").json()["user_id"], account_id)

        # 新游客会话登录时合并进已有账号
        guest_c = str(uuid.uuid4())
        client_c = TestClient(self.app)
        client_c.cookies.set(COOKIE_NAME, guest_c)
        self.store.record_message(guest_c, "thread-c", "C 设备上的游客会话")
        login_c = client_c.post(
            "/api/v1/auth/login",
            json={"username": "Alice", "password": "secret123"},
        )
        self.assertEqual(login_c.json()["merged_sessions"], 1)
        sessions = client_c.get("/sessions").json()["sessions"]
        self.assertEqual(
            {s["thread_id"] for s in sessions}, {"thread-a", "thread-c"}
        )

    def test_logout_revokes_token_and_falls_back_to_guest(self):
        guest_uid = str(uuid.uuid4())
        client = TestClient(self.app)
        client.cookies.set(COOKIE_NAME, guest_uid)
        login = client.post(
            "/api/v1/auth/register",
            json={"username": "Alice", "password": "secret123"},
        )
        self.assertEqual(login.status_code, 200)
        account_id = login.json()["user"]["id"]
        token = client.cookies.get(SESSION_COOKIE_NAME)
        self.assertTrue(token)

        logout = client.post("/api/v1/auth/logout")
        self.assertEqual(logout.status_code, 200)
        self.assertEqual(logout.json(), {"ok": True, "authenticated": False})
        # 旧 token 即使被复制也不再有效
        raw = TestClient(self.app)
        raw.cookies.set(COOKIE_NAME, guest_uid)
        raw.cookies.set(SESSION_COOKIE_NAME, token)
        self.assertNotEqual(raw.get("/whoami").json()["user_id"], account_id)
        self.assertIsNone(raw.get("/whoami").json()["account"])
        # 登出后回到游客状态
        self.assertIsNone(client.get("/api/v1/auth/me").json()["user"])
        self.assertEqual(client.get("/whoami").json()["user_id"], guest_uid)

    def test_validation_and_error_status(self):
        bad_user = self.client.post(
            "/api/v1/auth/register",
            json={"username": "a", "password": "secret123"},
        )
        self.assertEqual(bad_user.status_code, 422)
        bad_password = self.client.post(
            "/api/v1/auth/register",
            json={"username": "Alice", "password": "123"},
        )
        self.assertEqual(bad_password.status_code, 422)
        ok = self.client.post(
            "/api/v1/auth/register",
            json={"username": "Alice", "password": "secret123"},
        )
        self.assertEqual(ok.status_code, 200)
        duplicate = TestClient(self.app).post(
            "/api/v1/auth/register",
            json={"username": "alice", "password": "another123"},
        )
        self.assertEqual(duplicate.status_code, 409)
        wrong = TestClient(self.app).post(
            "/api/v1/auth/login",
            json={"username": "Alice", "password": "wrong-pass"},
        )
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual(wrong.json()["detail"], "用户名或密码错误")
        self.assertIn(f"{SESSION_COOKIE_NAME}=", ok.headers["set-cookie"])

    def test_rename_and_password_routes_require_login(self):
        # 未登录时两条路由都返回 401
        self.assertEqual(self.client.patch("/api/v1/auth/me", json={"username": "Bob"}).status_code, 401)
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/password",
                json={"current_password": "x", "new_password": "secret999"},
            ).status_code,
            401,
        )

        register = self.client.post(
            "/api/v1/auth/register",
            json={"username": "Alice", "password": "secret123"},
        )
        account_id = register.json()["user"]["id"]

        # 改名：成功后 identity 与 auth/me 都反映新用户名，账号 id 不变
        renamed = self.client.patch("/api/v1/auth/me", json={"username": "Alice2"})
        self.assertEqual(renamed.status_code, 200)
        self.assertEqual(renamed.json()["user"]["username"], "Alice2")
        self.assertEqual(renamed.json()["user"]["id"], account_id)
        self.assertEqual(self.client.get("/api/v1/identity").json()["user"]["username"], "Alice2")

        # 改名仍用旧 token；旧用户名不再能登录，新用户名可以
        self.assertEqual(
            TestClient(self.app).post(
                "/api/v1/auth/login",
                json={"username": "Alice", "password": "secret123"},
            ).status_code,
            401,
        )
        self.assertEqual(
            TestClient(self.app).post(
                "/api/v1/auth/login",
                json={"username": "alice2", "password": "secret123"},
            ).status_code,
            200,
        )

        # 改密码：当前密码错误 422，正确后新密码可登录且当前 token 仍有效
        wrong = self.client.post(
            "/api/v1/auth/password",
            json={"current_password": "bad", "new_password": "secret999"},
        )
        self.assertEqual(wrong.status_code, 422)
        changed = self.client.post(
            "/api/v1/auth/password",
            json={"current_password": "secret123", "new_password": "secret999"},
        )
        self.assertEqual(changed.status_code, 200)
        self.assertTrue(self.client.get("/api/v1/auth/me").json()["authenticated"])
        self.assertEqual(
            TestClient(self.app).post(
                "/api/v1/auth/login",
                json={"username": "Alice2", "password": "secret999"},
            ).status_code,
            200,
        )

    def test_first_account_inherits_legacy_and_anonymous_data_once(self):
        other_db = self.make_temp_dir() / "genshin.db"
        other_store = SessionStore(other_db)
        self.store.record_message("legacy", "legacy-thread", "旧库会话")
        self.store.record_answer("legacy", "legacy-thread", "旧回答")
        other_store.record_message("anon-old", "anon-thread", "旧匿名会话")
        other_store.record_answer("anon-old", "anon-thread", "旧匿名回答")
        other_store.save_summary("anon-old", "anon-thread", "旧摘要", 2)

        app = _build_app(
            self.account_store,
            self.store,
            [str(self.session_db), str(other_db)],
        )
        first_client = TestClient(app)
        first = first_client.post(
            "/api/v1/auth/register",
            json={"username": "First", "password": "secret123"},
        )
        self.assertEqual(first.status_code, 200)
        first_id = first.json()["user"]["id"]
        self.assertEqual(first.json()["inherited_sessions"], 2)
        self.assertEqual(
            {s["thread_id"] for s in self.store.list_sessions(first_id)},
            {"legacy-thread"},
        )
        self.assertEqual(
            {s["thread_id"] for s in other_store.list_sessions(first_id)},
            {"anon-thread"},
        )
        # 消息索引和摘要也一起转给账号，搜索/摘要仍可用
        self.assertEqual(
            [s["thread_id"] for s in other_store.list_sessions(first_id, query="旧匿名回答")],
            ["anon-thread"],
        )
        self.assertIsNotNone(other_store.get_summary(first_id, "anon-thread"))

        # 第二个账号不会再次继承旧数据
        second_client = TestClient(app)
        second = second_client.post(
            "/api/v1/auth/register",
            json={"username": "Second", "password": "secret456"},
        )
        self.assertEqual(second.status_code, 200)
        second_id = second.json()["user"]["id"]
        self.assertEqual(second.json()["inherited_sessions"], 0)
        self.assertEqual(self.store.list_sessions(second_id), [])
        self.assertEqual(other_store.list_sessions(second_id), [])
        self.assertNotEqual(first_id, second_id)

    def test_shared_account_db_across_services(self):
        # 模拟 8001/8002 两个进程共用同一账号库，但各自持有不同 SessionStore
        second_db = self.make_temp_dir() / "genshin.db"
        second_store = SessionStore(second_db)
        second_account_store = AccountStore(self.account_db)
        app2 = _build_app(
            second_account_store, second_store, [str(self.session_db), str(second_db)]
        )
        client1 = TestClient(self.app)
        login = client1.post(
            "/api/v1/auth/register",
            json={"username": "Alice", "password": "secret123"},
        )
        token = client1.cookies.get(SESSION_COOKIE_NAME)
        self.assertTrue(token)

        client2 = TestClient(app2)
        guest_x = str(uuid.uuid4())
        client2.cookies.set(SESSION_COOKIE_NAME, token)
        client2.cookies.set(COOKIE_NAME, guest_x)
        me = client2.get("/api/v1/auth/me")
        self.assertTrue(me.json()["authenticated"])
        self.assertEqual(me.json()["user"]["id"], login.json()["user"]["id"])

        # 在第二个服务上的游客会话登录后也会合并到两个服务的账号数据
        self.store.record_message(guest_x, "chef-thread", "私厨游客会话")
        second_store.record_message(guest_x, "genshin-thread", "原神游客会话")
        login2 = client2.post(
            "/api/v1/auth/login",
            json={"username": "Alice", "password": "secret123"},
        )
        self.assertEqual(login2.status_code, 200)
        account_id = login2.json()["user"]["id"]
        self.assertEqual(
            [s["thread_id"] for s in self.store.list_sessions(account_id)],
            ["chef-thread"],
        )
        self.assertEqual(
            [s["thread_id"] for s in second_store.list_sessions(account_id)],
            ["genshin-thread"],
        )


if __name__ == "__main__":
    unittest.main()
