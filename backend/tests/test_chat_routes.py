"""对话路由与编排层测试。

重点覆盖 P0-1 的回归：`prepare_request` 必须被 await，用户消息要真的落库，
否则会话列表为空、归属校验失效、重新生成找不到会话。
"""

from __future__ import annotations

import unittest

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.agent.base import ModeConfig
from app.agent.registry import _REGISTRY, register
from app.api.deps import get_user_id
from app.api.routes.chat import build_chat_router, build_session_router
from app.core.db import create_runtime
from app.services import orchestrator
from tests.helpers import EchoModel, TempDirMixin

TEST_MODE_KEY = "test-mode"


class ChatRouteTests(TempDirMixin, unittest.TestCase):
    def setUp(self):
        db_path = self.make_temp_dir() / "chat.db"
        self.runtime = create_runtime(db_path)
        self.addCleanup(self.runtime.connection.close)

        # 用假模型注册一个测试模式，避免真实调用百炼。
        self._origin_registry = dict(_REGISTRY)
        self.addCleanup(self._restore_registry)
        register(
            ModeConfig(
                key=TEST_MODE_KEY,
                title="测试模式",
                model_factory=lambda _name: EchoModel(reply="测试回答"),
            )
        )

        # 把编排层的运行时换成临时库，测试数据不落真实会话库。
        self._origin_runtime = orchestrator._runtime
        self._origin_modes = dict(orchestrator._modes)
        orchestrator._runtime = self.runtime
        orchestrator._modes.clear()
        self.addCleanup(self._restore_orchestrator)

        app = FastAPI()
        app.include_router(build_chat_router(), prefix="/api/v1")
        mode = orchestrator.get_mode_runtime(TEST_MODE_KEY)
        app.include_router(
            build_session_router(
                self.runtime.session_store,
                describe_session=mode.describe_session,
                get_messages=mode.get_messages,
                clear_messages=mode.clear_messages,
            ),
            prefix="/api/v1",
        )
        self.app = app
        self.client = TestClient(app)

    def _restore_registry(self):
        _REGISTRY.clear()
        _REGISTRY.update(self._origin_registry)

    def _restore_orchestrator(self):
        orchestrator._runtime = self._origin_runtime
        orchestrator._modes.clear()
        orchestrator._modes.update(self._origin_modes)

    def _as(self, user_id: str):
        self.app.dependency_overrides[get_user_id] = lambda: user_id
        return self.client

    def _post(self, user_id: str, payload: dict):
        return self._as(user_id).post(
            "/api/v1/chat/stream/events", json=payload
        )

    def test_user_message_is_recorded(self):
        # 回归 P0-1：prepare_request 未 await 时，用户消息不会落库。
        response = self._post(
            "user-a", {"agent": TEST_MODE_KEY, "thread_id": "t-1", "message": "你好"}
        )
        self.assertEqual(response.status_code, 200)
        rows = self.runtime.session_store.list_sessions("user-a")
        self.assertEqual([row["thread_id"] for row in rows], ["t-1"])
        self.assertEqual(rows[0]["title"], "你好")

    def test_answer_is_indexed_after_stream(self):
        self._post(
            "user-a", {"agent": TEST_MODE_KEY, "thread_id": "t-2", "message": "天气"}
        )
        hits = self.runtime.session_store.list_sessions("user-a", query="测试回答")
        self.assertEqual([row["thread_id"] for row in hits], ["t-2"])

    def test_empty_message_is_rejected(self):
        response = self._post(
            "user-a", {"agent": TEST_MODE_KEY, "thread_id": "t-3", "message": "  "}
        )
        self.assertEqual(response.status_code, 422)

    def test_invalid_thread_id_is_rejected(self):
        response = self._post(
            "user-a", {"agent": TEST_MODE_KEY, "thread_id": "", "message": "你好"}
        )
        self.assertEqual(response.status_code, 422)

    def test_illegal_model_name_is_rejected(self):
        response = self._post(
            "user-a",
            {
                "agent": TEST_MODE_KEY,
                "thread_id": "t-4",
                "message": "你好",
                "model": "bad model;drop",
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_sessions_are_isolated_between_users(self):
        self._post(
            "user-a", {"agent": TEST_MODE_KEY, "thread_id": "t-5", "message": "私密问题"}
        )
        # 另一个用户即使知道 thread_id，也拿不到会话列表与消息
        listed = self._as("user-b").get("/api/v1/chat/sessions")
        self.assertEqual(listed.json()["sessions"], [])
        messages = self._as("user-b").get("/api/v1/chat/messages?thread_id=t-5")
        self.assertEqual(messages.status_code, 404)

    def test_history_is_readable_by_owner(self):
        self._post(
            "user-a", {"agent": TEST_MODE_KEY, "thread_id": "t-6", "message": "我的问题"}
        )
        messages = self._as("user-a").get("/api/v1/chat/messages?thread_id=t-6")
        self.assertEqual(messages.status_code, 200)
        roles = [m["role"] for m in messages.json()["messages"]]
        self.assertIn("user", roles)

    def test_regenerate_on_missing_session_returns_404(self):
        response = self._post(
            "user-a",
            {"agent": TEST_MODE_KEY, "thread_id": "missing", "message": "", "regenerate": True},
        )
        self.assertEqual(response.status_code, 404)

    def test_delete_session_removes_history(self):
        self._post(
            "user-a", {"agent": TEST_MODE_KEY, "thread_id": "t-7", "message": "待删除"}
        )
        deleted = self._as("user-a").delete("/api/v1/chat/sessions/t-7")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(self.runtime.session_store.list_sessions("user-a"), [])

    def test_messages_route_rejects_illegal_thread_id(self):
        # query / path 参数不走请求体 schema，必须在路由层单独收口。
        response = self._as("user-a").get("/api/v1/chat/messages?thread_id=bad%20id%21")
        self.assertEqual(response.status_code, 422)

    def test_session_path_rejects_illegal_thread_id(self):
        deleted = self._as("user-a").delete("/api/v1/chat/sessions/bad%20id%21")
        self.assertEqual(deleted.status_code, 422)
        renamed = self._as("user-a").patch(
            "/api/v1/chat/sessions/bad%20id%21", json={"title": "新标题"}
        )
        self.assertEqual(renamed.status_code, 422)


class ModelResolutionTests(unittest.TestCase):
    def test_default_model_is_allowed(self):
        self.assertTrue(orchestrator.resolve_request_model(None))

    def test_excluded_model_is_rejected(self):
        from app.core.config import MODELS_EXCLUDE

        excluded = next(iter(MODELS_EXCLUDE), None)
        if not excluded:
            self.skipTest("没有配置 MODELS_EXCLUDE")
        with self.assertRaises(HTTPException):
            orchestrator.resolve_request_model(excluded)

    def test_illegal_model_name_is_rejected(self):
        with self.assertRaises(HTTPException):
            orchestrator.resolve_request_model("bad name;drop")


if __name__ == "__main__":
    unittest.main()
