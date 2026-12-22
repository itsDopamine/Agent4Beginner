"""用户维度隔离与安全边界测试。

覆盖审查报告里 P0-1 / P0-2 / P0-3 / P1-4 / P1-5 / P1-6 / P1-7 / P1-8 / P2-9
这些修复点：跨用户数据不可见、请求参数有界、限流可用、超时判定正确。
"""

from __future__ import annotations

import sqlite3
import unittest
from pathlib import Path

import httpx
import openai
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.base import empty_checkpoint
from pydantic import ValidationError

from app.core.config import MAX_MESSAGE_CHARS
from app.core.errors import is_timeout
from app.core.identity import cors_allows_credentials, get_cors_origins
from app.core.ratelimit import SlidingWindowLimiter
from app.core.schemas import ChatRequest
from app.core.session_store import (
    SessionStore,
    claim_legacy_sessions,
    merge_guest_sessions,
)
from app.core.thread_key import (
    is_scoped,
    scope_prefix,
    scoped_thread_id,
    unscoped_thread_id,
)
from tests.helpers import TempDirMixin, make_checkpointer


class ThreadKeyTests(unittest.TestCase):
    def test_scope_round_trip(self):
        key = scoped_thread_id("user-1", "thread-1")
        self.assertEqual(key, "user-1::thread-1")
        self.assertEqual(unscoped_thread_id(key), "thread-1")
        self.assertEqual(scope_prefix("user-1"), "user-1::")
        self.assertTrue(is_scoped(key))

    def test_plain_thread_id_is_returned_as_is(self):
        self.assertEqual(unscoped_thread_id("thread-1"), "thread-1")
        self.assertFalse(is_scoped("thread-1"))

    def test_only_first_separator_splits(self):
        # 会话 id 里若含分隔符，按第一个拆即可还原用户维度
        self.assertEqual(unscoped_thread_id("u1::a::b"), "a::b")


class RateLimiterTests(unittest.TestCase):
    def test_allow_stops_after_limit(self):
        limiter = SlidingWindowLimiter(2, 60)
        self.assertTrue(limiter.allow("k"))
        self.assertTrue(limiter.allow("k"))
        self.assertFalse(limiter.allow("k"))

    def test_count_does_not_consume_quota(self):
        limiter = SlidingWindowLimiter(2, 60)
        self.assertEqual(limiter.count("k"), 0)
        self.assertEqual(limiter.count("k"), 0)
        limiter.record_failure("k")
        self.assertEqual(limiter.count("k"), 1)

    def test_reset_clears_failures(self):
        limiter = SlidingWindowLimiter(1, 60)
        limiter.record_failure("k")
        self.assertEqual(limiter.count("k"), 1)
        limiter.reset("k")
        self.assertEqual(limiter.count("k"), 0)

    def test_retry_after_reports_wait_time(self):
        limiter = SlidingWindowLimiter(1, 30)
        limiter.allow("k")
        self.assertGreater(limiter.retry_after("k"), 0)


class ChatRequestValidationTests(unittest.TestCase):
    def test_empty_thread_id_is_rejected(self):
        with self.assertRaises(ValidationError):
            ChatRequest(message="你好", thread_id="")

    def test_thread_id_with_illegal_chars_is_rejected(self):
        with self.assertRaises(ValidationError):
            ChatRequest(message="你好", thread_id="../etc/passwd")

    def test_overlong_message_is_rejected(self):
        with self.assertRaises(ValidationError):
            ChatRequest(message="字" * (MAX_MESSAGE_CHARS + 1), thread_id="t-1")

    def test_illegal_model_name_is_rejected(self):
        with self.assertRaises(ValidationError):
            ChatRequest(message="你好", thread_id="t-1", model="a b;drop")

    def test_valid_request_passes(self):
        request = ChatRequest(message="你好", thread_id="t-1")
        self.assertEqual(request.agent, "general")
        self.assertIsNone(request.model)


class CorsTests(unittest.TestCase):
    def test_wildcard_origin_disables_credentials(self):
        # 通配符 + 凭证 = 任意站点都能带着用户 Cookie 调接口，必须禁掉凭证。
        self.assertFalse(cors_allows_credentials(["*"]))
        self.assertTrue(cors_allows_credentials(["http://localhost:3000"]))

    def test_default_origins_allow_credentials(self):
        self.assertTrue(cors_allows_credentials(get_cors_origins()))


class TimeoutClassificationTests(unittest.TestCase):
    def test_sdk_timeouts_are_recognised(self):
        # httpx.ReadTimeout / openai.APITimeoutError 都不是内置 TimeoutError 子类，
        # 只写 `except TimeoutError` 是抓不到的。
        self.assertTrue(is_timeout(httpx.ReadTimeout("t")))
        self.assertTrue(is_timeout(httpx.ConnectTimeout("t")))
        self.assertTrue(is_timeout(openai.APITimeoutError(request=httpx.Request("GET", "https://x"))))
        self.assertTrue(is_timeout(TimeoutError()))
        self.assertFalse(is_timeout(RuntimeError("boom")))


class CheckpointIsolationTests(TempDirMixin, unittest.TestCase):
    """checkpoint 用「用户 + 会话」复合键：越权在存储层就不可能。"""

    def setUp(self):
        db_path = self.make_temp_dir() / "chat.db"
        self.db_path = db_path
        self.con, self.saver = make_checkpointer(db_path)
        self.addCleanup(self.con.close)

    def _put(self, thread_id: str, text: str) -> None:
        checkpoint = empty_checkpoint()
        checkpoint["channel_values"] = {"messages": [HumanMessage(content=text)]}
        self.saver.put(
            {"configurable": {"thread_id": thread_id, "checkpoint_ns": ""}},
            checkpoint,
            {"source": "input", "step": 0},
            {},
        )

    def _read(self, thread_id: str) -> list[str]:
        row = self.saver.get_tuple(
            {"configurable": {"thread_id": thread_id, "checkpoint_ns": ""}}
        )
        if not row:
            return []
        return [m.content for m in row.checkpoint["channel_values"]["messages"]]

    def test_other_user_cannot_read_checkpoint(self):
        self._put(scoped_thread_id("user-a", "shared-thread"), "A 的私密消息")
        self.assertEqual(self._read(scoped_thread_id("user-a", "shared-thread")), ["A 的私密消息"])
        # 同一 thread_id 在别的用户命名空间下是另一条记录
        self.assertEqual(self._read(scoped_thread_id("user-b", "shared-thread")), [])

    def test_raw_thread_id_does_not_see_scoped_data(self):
        # 旧模型的裸键不应该再能命中任何数据
        self._put(scoped_thread_id("user-a", "shared-thread"), "A 的私密消息")
        self.assertEqual(self._read("shared-thread"), [])

    def test_backfill_only_sees_own_prefix(self):
        store = SessionStore(self.db_path)
        self._put(scoped_thread_id("user-a", "t-a"), "A 的消息")
        self._put(scoped_thread_id("user-b", "t-b"), "B 的消息")

        def describe(user_id: str, thread_id: str):
            return {
                "title": f"标题-{thread_id}",
                "preview": "预览",
                "created_at": 1,
                "updated_at": 2,
            }

        self.assertEqual(store.backfill(describe, "user-a"), 1)
        self.assertEqual(store.backfill(describe, "user-b"), 1)
        self.assertEqual(
            [s["thread_id"] for s in store.list_sessions("user-a")], ["t-a"]
        )
        self.assertEqual(
            [s["thread_id"] for s in store.list_sessions("user-b")], ["t-b"]
        )


class RebindCheckpointTests(TempDirMixin, unittest.TestCase):
    def test_rebind_moves_rows_between_keys(self):
        db_path = self.make_temp_dir() / "chat.db"
        con, saver = make_checkpointer(db_path)
        self.addCleanup(con.close)
        from app.core.session_store import rebind_checkpoint_threads

        checkpoint = empty_checkpoint()
        saver.put(
            {"configurable": {"thread_id": "old", "checkpoint_ns": ""}},
            checkpoint,
            {"source": "input", "step": 0},
            {},
        )
        raw = sqlite3.connect(str(db_path))
        changed = rebind_checkpoint_threads(raw, {"old": "user-1::old"})
        raw.commit()
        rows = raw.execute("SELECT thread_id FROM checkpoints").fetchall()
        raw.close()
        self.assertEqual(changed, 2)
        self.assertEqual([r[0] for r in rows], ["user-1::old"])


class ScopeMigrationConflictTests(TempDirMixin, unittest.TestCase):
    """回归：游客合并 / 旧数据继承遇到同名 thread_id 时不得覆盖目标用户数据。"""

    def _make_db(self) -> Path:
        db_path = self.make_temp_dir() / "chat.db"
        SessionStore(db_path)
        con, _saver = make_checkpointer(db_path)
        con.close()
        return db_path

    @staticmethod
    def _put_marker(db_path: Path, scoped_id: str, marker: bytes) -> None:
        con = sqlite3.connect(str(db_path), timeout=5)
        con.execute("PRAGMA busy_timeout=5000")
        con.execute(
            "INSERT OR IGNORE INTO checkpoints "
            "(thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id, "
            "type, checkpoint, metadata) VALUES (?, '', ?, NULL, 'msgpack', ?, '{}')",
            (scoped_id, f"cp-{marker.decode()}", marker),
        )
        con.commit()
        con.close()

    @staticmethod
    def _markers(db_path: Path) -> dict[str, bytes]:
        con = sqlite3.connect(str(db_path), timeout=5)
        con.execute("PRAGMA busy_timeout=5000")
        rows = con.execute(
            "SELECT thread_id, checkpoint FROM checkpoints ORDER BY thread_id"
        ).fetchall()
        con.close()
        return {str(tid): bytes(blob) for tid, blob in rows}

    def test_merge_guest_preserves_conflicting_checkpoint(self):
        db_path = self._make_db()
        store = SessionStore(db_path)
        store.record_message("account", "T1", "账号自己的消息")
        store.record_message("guest", "T1", "游客冲突消息")
        store.record_message("guest", "T2", "游客独有消息")
        self._put_marker(db_path, "account::T1", b"ACCOUNT")
        self._put_marker(db_path, "guest::T1", b"GUEST")
        self._put_marker(db_path, "guest::T2", b"GUEST2")

        self.assertEqual(merge_guest_sessions(db_path, "guest", "account"), 1)
        markers = self._markers(db_path)
        self.assertEqual(markers.get("account::T1"), b"ACCOUNT")
        self.assertEqual(markers.get("guest::T1"), b"GUEST")
        self.assertEqual(markers.get("account::T2"), b"GUEST2")
        self.assertEqual(store.list_sessions("account", query="游客冲突消息"), [])
        self.assertIsNotNone(store.get_session("guest", "T1"))

    def test_claim_legacy_preserves_conflicting_checkpoint_and_index(self):
        db_path = self._make_db()
        store = SessionStore(db_path)
        store.record_message("legacy", "T1", "旧匿名隐私消息")
        store.record_message("account", "T1", "账号自己的消息")
        self._put_marker(db_path, "legacy::T1", b"OLD")
        self._put_marker(db_path, "account::T1", b"ACCOUNT")

        self.assertEqual(
            claim_legacy_sessions(db_path, "account", include_anonymous=True), 0
        )
        markers = self._markers(db_path)
        self.assertEqual(markers.get("account::T1"), b"ACCOUNT")
        self.assertEqual(markers.get("legacy::T1"), b"OLD")
        self.assertEqual(store.list_sessions("account", query="旧匿名隐私消息"), [])
        self.assertIsNotNone(store.get_session("legacy", "T1"))


if __name__ == "__main__":
    unittest.main()
