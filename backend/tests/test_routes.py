"""HTTP 路由测试：匿名身份隔离、旧数据继承、SSE 契约、搜索与私厨接入。"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import unittest
import uuid
from unittest import mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

import genshin.api.v1.chat as genshin_chat
from shared.identity import COOKIE_NAME, IdentityMiddleware, add_cors_middleware, router as identity_router
from shared.session_store import SessionStore
from tests.helpers import TempDirMixin


def _cookie(uid: str) -> dict[str, str]:
    return {"Cookie": f"{COOKIE_NAME}={uid}"}


def _build_app(chat_router, store: SessionStore) -> FastAPI:
    app = FastAPI()
    app.add_middleware(IdentityMiddleware, cookie_secure=False)
    add_cors_middleware(app)
    app.include_router(identity_router, prefix="/api/v1")
    app.include_router(chat_router, prefix="/api/v1")
    return app


class GenshinChatRouteTests(TempDirMixin, unittest.TestCase):
    def setUp(self):
        self.db_path = self.make_temp_dir() / "genshin.db"
        self.store = SessionStore(self.db_path)
        self.stream_calls: list[dict] = []
        self.legacy_calls: list[dict] = []
        self.reset_calls: list[tuple] = []
        self.messages_result: list[dict] = []
        self.describe_result = {"value": None}

        async def fake_stream_events(
            user_id, prompt, thread_id, model=None, *, regenerate=False
        ):
            self.stream_calls.append(
                {
                    "user_id": user_id,
                    "prompt": prompt,
                    "thread_id": thread_id,
                    "model": model,
                    "regenerate": regenerate,
                }
            )
            yield ("text", {"delta": "回答片段"})
            yield ("done", {"thread_id": thread_id})

        async def fake_stream_answer(
            user_id, prompt, thread_id, model=None, *, regenerate=False
        ):
            self.legacy_calls.append({"prompt": prompt, "regenerate": regenerate})
            yield "旧协议回答"

        async def fake_reset(thread_id, model=None):
            self.reset_calls.append((thread_id, model))

        def fake_get_messages(thread_id):
            return list(self.messages_result)

        def fake_describe(thread_id):
            return self.describe_result["value"]

        self.patchers = [
            mock.patch.object(genshin_chat, "session_store", self.store),
            mock.patch.object(genshin_chat, "stream_events", fake_stream_events),
            mock.patch.object(genshin_chat, "stream_answer", fake_stream_answer),
            mock.patch.object(
                genshin_chat, "reset_tail_for_regenerate", fake_reset
            ),
            mock.patch.object(genshin_chat, "get_messages", fake_get_messages),
            mock.patch.object(genshin_chat, "describe_session", fake_describe),
            mock.patch.object(genshin_chat, "clear_messages", lambda thread_id: None),
        ]
        for patcher in self.patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.app = _build_app(genshin_chat.router, self.store)
        self.client = TestClient(self.app)
        self.uid_a = str(uuid.uuid4())
        self.uid_b = str(uuid.uuid4())

    def test_identity_issues_cookie_for_missing_cookie(self):
        response = self.client.get("/api/v1/identity", headers=_cookie(self.uid_a))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"ok": True, "authenticated": False, "user": None},
        )
        # 未带 Cookie 时首次访问签发新身份
        fresh = self.client.get("/api/v1/identity")
        self.assertIn(COOKIE_NAME, fresh.headers.get("set-cookie", ""))

    def test_sessions_and_messages_are_isolated_by_cookie(self):
        self.store.record_message(self.uid_a, "t-a", "A 的会话标题")
        self.store.record_answer(self.uid_a, "t-a", "A 的回答正文", now=2000)
        self.messages_result = [{"role": "user", "content": "A 的会话标题"}]

        list_a = self.client.get("/api/v1/chat/sessions", headers=_cookie(self.uid_a))
        self.assertEqual(list_a.status_code, 200)
        self.assertEqual(
            [s["thread_id"] for s in list_a.json()["sessions"]], ["t-a"]
        )
        list_b = self.client.get("/api/v1/chat/sessions", headers=_cookie(self.uid_b))
        self.assertEqual(list_b.json()["sessions"], [])

        self.assertEqual(
            self.client.get(
                "/api/v1/chat/messages?thread_id=t-a", headers=_cookie(self.uid_a)
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(
                "/api/v1/chat/messages?thread_id=t-a", headers=_cookie(self.uid_b)
            ).status_code,
            404,
        )
        # 不存在的会话同样返回 404，不暴露存在性差异
        self.assertEqual(
            self.client.get(
                "/api/v1/chat/messages?thread_id=missing",
                headers=_cookie(self.uid_a),
            ).status_code,
            404,
        )

    def test_foreign_user_cannot_write_rename_or_delete(self):
        self.store.record_message(self.uid_a, "t-a", "A 的会话")
        # B 向 A 的会话发消息：record_message 抛归属错误 → 404
        response = self.client.post(
            "/api/v1/chat/stream/events",
            headers=_cookie(self.uid_b),
            json={"thread_id": "t-a", "message": "冒名提问"},
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.stream_calls, [])

        self.assertEqual(
            self.client.patch(
                "/api/v1/chat/sessions/t-a",
                headers=_cookie(self.uid_b),
                json={"title": "偷改标题"},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.delete(
                "/api/v1/chat/sessions/t-a", headers=_cookie(self.uid_b)
            ).status_code,
            404,
        )
        # A 自己的操作正常
        renamed = self.client.patch(
            "/api/v1/chat/sessions/t-a",
            headers=_cookie(self.uid_a),
            json={"title": "新标题"},
        )
        self.assertEqual(renamed.status_code, 200)
        self.assertEqual(renamed.json()["session"]["title"], "新标题")
        deleted = self.client.delete(
            "/api/v1/chat/sessions/t-a", headers=_cookie(self.uid_a)
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(deleted.json(), {"success": True})
        self.assertEqual(
            self.client.get(
                "/api/v1/chat/messages?thread_id=t-a", headers=_cookie(self.uid_a)
            ).status_code,
            404,
        )

    def test_legacy_session_is_not_claimed_by_anonymous_visitor(self):
        self.store.record_message("legacy", "old-thread", "旧会话")
        first = self.client.get("/api/v1/chat/sessions", headers=_cookie(self.uid_a))
        self.assertEqual(first.json()["sessions"], [])
        second = self.client.get("/api/v1/chat/sessions", headers=_cookie(self.uid_b))
        self.assertEqual(second.json()["sessions"], [])
        # 旧数据仍在 legacy 名下，等待首个注册账号继承
        self.assertIsNotNone(self.store.get_session("legacy", "old-thread"))

    def test_validation_and_sse_event_stream(self):
        self.store.record_message(self.uid_a, "t-a", "初始问题")
        self.store.record_answer(self.uid_a, "t-a", "旧回答")

        blank = self.client.post(
            "/api/v1/chat/stream/events",
            headers=_cookie(self.uid_a),
            json={"thread_id": "new-thread", "message": "   "},
        )
        self.assertEqual(blank.status_code, 422)

        missing = self.client.post(
            "/api/v1/chat/stream/events",
            headers=_cookie(self.uid_a),
            json={"thread_id": "nope", "regenerate": True},
        )
        self.assertEqual(missing.status_code, 404)

        response = self.client.post(
            "/api/v1/chat/stream/events",
            headers=_cookie(self.uid_a),
            json={"thread_id": "t-a", "message": "  新问题  ", "model": "m1"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("text/event-stream"))
        self.assertIn("event: text", response.text)
        self.assertIn('"delta": "回答片段"', response.text)
        self.assertIn("event: done", response.text)
        self.assertEqual(
            self.stream_calls[-1],
            {
                "user_id": self.uid_a,
                "prompt": "新问题",
                "thread_id": "t-a",
                "model": "m1",
                "regenerate": False,
            },
        )
        session = self.store.get_session(self.uid_a, "t-a")
        self.assertEqual(session["preview"], "新问题")
        # 模拟本轮回答已完成并写入索引
        self.store.record_answer(self.uid_a, "t-a", "待重生成的回答")
        self.assertEqual(
            [s["thread_id"] for s in self.store.list_sessions(self.uid_a, query="待重生成的回答")],
            ["t-a"],
        )

        # regenerate=true 忽略 message，清理尾部并删除本轮助手索引
        regen = self.client.post(
            "/api/v1/chat/stream/events",
            headers=_cookie(self.uid_a),
            json={
                "thread_id": "t-a",
                "message": "应被忽略",
                "regenerate": True,
                "model": "m2",
            },
        )
        self.assertEqual(regen.status_code, 200)
        self.assertEqual(self.reset_calls, [("t-a", "m2")])
        self.assertEqual(self.stream_calls[-1]["prompt"], None)
        self.assertTrue(self.stream_calls[-1]["regenerate"])
        # 本轮助手回答被删除，更早轮次的回答与用户消息索引保留
        self.assertEqual(
            self.store.list_sessions(self.uid_a, query="待重生成的回答"), []
        )
        self.assertEqual(
            [s["thread_id"] for s in self.store.list_sessions(self.uid_a, query="旧回答")],
            ["t-a"],
        )
        self.assertEqual(
            [s["thread_id"] for s in self.store.list_sessions(self.uid_a, query="初始问题")],
            ["t-a"],
        )

        legacy = self.client.post(
            "/api/v1/chat/stream",
            headers=_cookie(self.uid_a),
            json={"thread_id": "t-a", "message": "旧协议提问"},
        )
        self.assertEqual(legacy.status_code, 200)
        self.assertEqual(legacy.text, "旧协议回答")
        self.assertEqual(self.legacy_calls[-1]["prompt"], "旧协议提问")

    def test_backfill_and_search_query(self):
        con = sqlite3.connect(str(self.db_path))
        con.execute("CREATE TABLE checkpoints (thread_id TEXT)")
        con.execute("INSERT INTO checkpoints VALUES ('ck-1')")
        con.commit()
        con.close()
        self.describe_result["value"] = {
            "title": "旧 checkpoint 会话",
            "preview": "旧预览",
            "created_at": 10,
            "updated_at": 20,
        }

        response = self.client.get(
            "/api/v1/chat/sessions", headers=_cookie(self.uid_a)
        )
        self.assertEqual(
            [s["thread_id"] for s in response.json()["sessions"]], ["ck-1"]
        )
        # 另一个用户不继承这条回填会话
        other = self.client.get("/api/v1/chat/sessions", headers=_cookie(self.uid_b))
        self.assertEqual(other.json()["sessions"], [])

        self.messages_result = [
            {"role": "user", "content": "普通提问"},
            {"role": "assistant", "content": "包含检索关键词的旧回答"},
        ]
        found = self.client.get(
            "/api/v1/chat/sessions?q=检索关键词", headers=_cookie(self.uid_a)
        )
        self.assertEqual(
            [s["thread_id"] for s in found.json()["sessions"]], ["ck-1"]
        )
        not_found = self.client.get(
            "/api/v1/chat/sessions?q=不存在的词", headers=_cookie(self.uid_a)
        )
        self.assertEqual(not_found.json()["sessions"], [])
        # limit/offset 参数生效
        paged = self.client.get(
            "/api/v1/chat/sessions?limit=1&offset=0", headers=_cookie(self.uid_a)
        )
        self.assertEqual(len(paged.json()["sessions"]), 1)


class ChefRouteIsolationTests(TempDirMixin, unittest.TestCase):
    def setUp(self):
        from app.api.v1 import chat as chef_chat

        self.db_path = self.make_temp_dir() / "chef.db"
        self.store = SessionStore(self.db_path)
        self.patchers = [
            mock.patch.object(chef_chat, "session_store", self.store),
            mock.patch.object(
                chef_chat, "get_messages", lambda thread_id: [{"role": "user", "content": "x"}]
            ),
            mock.patch.object(chef_chat, "describe_session", lambda thread_id: None),
            mock.patch.object(chef_chat, "clear_messages", lambda thread_id: None),
        ]
        for patcher in self.patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.app = _build_app(chef_chat.router, self.store)
        self.client = TestClient(self.app)
        self.uid_a = str(uuid.uuid4())
        self.uid_b = str(uuid.uuid4())

    def test_chef_history_is_isolated_by_same_cookie(self):
        self.store.record_message(self.uid_a, "chef-1", "番茄炒蛋做法")
        list_a = self.client.get("/api/v1/chat/sessions", headers=_cookie(self.uid_a))
        self.assertEqual(
            [s["thread_id"] for s in list_a.json()["sessions"]], ["chef-1"]
        )
        list_b = self.client.get("/api/v1/chat/sessions", headers=_cookie(self.uid_b))
        self.assertEqual(list_b.json()["sessions"], [])
        self.assertEqual(
            self.client.get(
                "/api/v1/chat/messages?thread_id=chef-1", headers=_cookie(self.uid_b)
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                "/api/v1/chat/messages?thread_id=chef-1", headers=_cookie(self.uid_a)
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/chat/stream",
                headers=_cookie(self.uid_b),
                json={"thread_id": "chef-1", "message": "冒名"},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.patch(
                "/api/v1/chat/sessions/chef-1",
                headers=_cookie(self.uid_b),
                json={"title": "偷改"},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.delete(
                "/api/v1/chat/sessions/chef-1", headers=_cookie(self.uid_b)
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.delete(
                "/api/v1/chat/sessions/chef-1", headers=_cookie(self.uid_a)
            ).status_code,
            200,
        )


class RouteExposureTests(unittest.TestCase):
    def test_genshin_exposes_identity_and_events_but_not_images(self):
        import genshin.main as genshin_main

        paths = genshin_main.app.openapi()["paths"]
        self.assertIn("/api/v1/identity", paths)
        self.assertIn("/api/v1/auth/register", paths)
        self.assertIn("/api/v1/auth/login", paths)
        self.assertIn("/api/v1/auth/logout", paths)
        self.assertIn("/api/v1/auth/me", paths)
        self.assertIn("/api/v1/chat/stream/events", paths)
        self.assertIn("/api/v1/rag/status", paths)
        self.assertNotIn("/api/v1/images", paths)

    def test_chef_keeps_images_route(self):
        import app.main as chef_main

        paths = chef_main.app.openapi()["paths"]
        self.assertIn("/api/v1/identity", paths)
        self.assertIn("/api/v1/auth/register", paths)
        self.assertIn("/api/v1/auth/login", paths)
        self.assertIn("/api/v1/images", paths)
        self.assertIn("/api/v1/chat/stream", paths)


if __name__ == "__main__":
    unittest.main()
