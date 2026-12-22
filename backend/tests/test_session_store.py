"""共享会话存储、迁移、隔离、搜索索引与滚动摘要读写测试。"""

from __future__ import annotations

import sqlite3
import unittest

from app.core.session_store import (
    LEGACY_USER_ID,
    SessionStore,
    claim_legacy_sessions,
    describe_from_history,
    make_preview,
    make_title,
    merge_guest_sessions,
    message_timestamp,
    parse_timestamp,
    stamp_message_time,
)
from tests.helpers import TempDirMixin


class SessionStoreTests(TempDirMixin, unittest.TestCase):
    def setUp(self):
        self.db_path = self.make_temp_dir() / "chat.db"
        self.store = SessionStore(self.db_path)

    def test_migrates_old_table_and_keep_legacy_rows(self):
        old_db = self.make_temp_dir() / "old.db"
        con = sqlite3.connect(str(old_db))
        con.execute(
            "CREATE TABLE chat_sessions (thread_id TEXT PRIMARY KEY, title TEXT NOT NULL, "
            "preview TEXT NOT NULL, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL)"
        )
        con.execute(
            "INSERT INTO chat_sessions VALUES ('old-1', '旧会话', '旧预览', 100, 200)"
        )
        con.commit()
        con.close()

        store = SessionStore(old_db)
        # 重复初始化幂等
        SessionStore(old_db)
        rows = store.list_sessions(LEGACY_USER_ID)
        self.assertEqual([row["thread_id"] for row in rows], ["old-1"])
        self.assertIsNone(store.get_session("someone", "old-1"))

    def test_claim_legacy_only_once(self):
        con = sqlite3.connect(str(self.db_path))
        con.execute(
            "INSERT INTO chat_sessions (thread_id, user_id, title, preview, created_at, updated_at) "
            "VALUES ('legacy-thread', 'legacy', '旧标题', '旧预览', 1, 2)"
        )
        con.commit()
        con.close()
        first = self.store.claim_legacy("user-a", now=10)
        second = self.store.claim_legacy("user-b", now=20)
        self.assertEqual(first, 1)
        self.assertEqual(second, 0)
        self.assertIsNotNone(self.store.get_session("user-a", "legacy-thread"))
        self.assertIsNone(self.store.get_session("user-b", "legacy-thread"))

    def test_claim_legacy_include_anonymous_transfers_messages_and_summary(self):
        self.store.record_message("legacy", "t-legacy", "旧会话")
        self.store.record_answer("legacy", "t-legacy", "旧回答正文")
        self.store.record_message("anon-uid", "t-anon", "旧匿名会话")
        self.store.record_answer("anon-uid", "t-anon", "匿名回答正文")
        self.store.save_summary("anon-uid", "t-anon", "旧摘要", covered_count=2)

        claimed = self.store.claim_legacy("account-1", include_anonymous=True)
        self.assertEqual(claimed, 2)
        self.assertEqual(
            {s["thread_id"] for s in self.store.list_sessions("account-1")},
            {"t-legacy", "t-anon"},
        )
        self.assertEqual(
            [s["thread_id"] for s in self.store.list_sessions("account-1", query="匿名回答正文")],
            ["t-anon"],
        )
        self.assertIsNotNone(self.store.get_summary("account-1", "t-anon"))
        # 一次性：第二次调用不再迁移
        self.assertEqual(
            self.store.claim_legacy("account-2", include_anonymous=True), 0
        )
        self.assertEqual(self.store.list_sessions("account-2"), [])

    def test_standalone_claim_and_merge_guest_sessions(self):
        self.store.record_message("guest-1", "t-guest", "游客会话")
        self.store.record_answer("guest-1", "t-guest", "游客回答正文")
        self.store.save_summary("guest-1", "t-guest", "游客摘要", covered_count=1)

        moved = merge_guest_sessions(self.db_path, "guest-1", "account-1")
        self.assertEqual(moved, 1)
        self.assertEqual(
            [s["thread_id"] for s in self.store.list_sessions("account-1", query="游客回答正文")],
            ["t-guest"],
        )
        self.assertIsNotNone(self.store.get_summary("account-1", "t-guest"))
        self.assertEqual(self.store.list_sessions("guest-1"), [])

        # 无冲突时整条会话连同索引与摘要一起迁移
        self.store.record_message("guest-1", "t-move", "待迁移会话")
        self.store.record_answer("guest-1", "t-move", "待迁移回答")
        self.store.save_summary("guest-1", "t-move", "待迁移摘要", covered_count=1)
        moved = merge_guest_sessions(self.db_path, "guest-1", "account-1")
        self.assertEqual(moved, 1)
        self.assertEqual(
            [s["thread_id"] for s in self.store.list_sessions("account-1", query="待迁移回答")],
            ["t-move"],
        )
        self.assertIsNotNone(self.store.get_summary("account-1", "t-move"))
        self.assertEqual(
            self.store.list_sessions("guest-1", query="待迁移回答"), []
        )

        # 独立函数一次继承全部非目标数据（含匿名历史），不存在旧库也能安全返回 0
        other_db = self.make_temp_dir() / "other.db"
        other_store = SessionStore(other_db)
        other_store.record_message("anon-old", "t-old", "旧匿名会话")
        self.assertEqual(
            claim_legacy_sessions(other_db, "account-1", include_anonymous=True), 1
        )
        self.assertIsNotNone(other_store.get_session("account-1", "t-old"))
        self.assertEqual(
            claim_legacy_sessions(
                self.make_temp_dir() / "missing.db",
                "account-1",
                include_anonymous=True,
            ),
            0,
        )

    def test_record_message_ownership(self):
        # 会话主键是 (thread_id, user_id)：别的用户用同一个 thread_id 只是
        # 各自新建一条会话，不会顶掉本用户的记录，也不会读到本用户的内容。
        session = self.store.record_message("u1", "t1", "  第一条   提问  ")
        self.assertEqual(session["title"], "第一条 提问")
        self.assertEqual(session["preview"], "第一条 提问")
        other = self.store.record_message("u2", "t1", "冒名消息")
        self.assertIsNotNone(other)
        self.assertEqual(other["title"], "冒名消息")
        # 原用户仍可继续追加，且自己的会话不受影响
        updated = self.store.record_message("u1", "t1", "追问")
        self.assertEqual(updated["title"], "第一条 提问")
        self.assertEqual(updated["preview"], "追问")
        self.assertFalse(self.store.record_answer("u1", "missing", "回答"))
        self.assertTrue(self.store.record_answer("u1", "t1", "助手回答内容"))
        # u2 有自己的 t1 会话，回答写进自己的会话，不会落到 u1 名下
        self.assertTrue(self.store.record_answer("u2", "t1", "冒名回答"))
        self.assertEqual(
            self.store.list_sessions("u1", query="冒名回答"), []
        )
        self.assertEqual(
            [s["thread_id"] for s in self.store.list_sessions("u2", query="冒名回答")],
            ["t1"],
        )
        # 互相隔离：各看各的会话列表
        self.assertEqual(
            [s["thread_id"] for s in self.store.list_sessions("u1")], ["t1"]
        )
        self.assertEqual(
            [s["thread_id"] for s in self.store.list_sessions("u2")], ["t1"]
        )
        self.assertEqual(
            self.store.list_sessions("u1", query="冒名消息"), []
        )

    def test_rename_and_delete_respect_ownership(self):
        self.store.record_message("u1", "t1", "问题")
        self.assertIsNone(self.store.rename_session("u2", "t1", "改标题"))
        renamed = self.store.rename_session("u1", "t1", "  新标题  ")
        self.assertEqual(renamed["title"], "新标题")
        long_title = "长" * 80
        self.assertEqual(
            self.store.rename_session("u1", "t1", long_title)["title"], "长" * 60
        )
        self.assertIsNone(self.store.rename_session("u1", "t1", "   "))
        self.assertFalse(self.store.delete_session("u2", "t1"))
        self.assertIsNotNone(self.store.get_session("u1", "t1"))
        self.assertTrue(self.store.delete_session("u1", "t1"))
        self.assertIsNone(self.store.get_session("u1", "t1"))

    def test_list_isolation_search_and_escaping(self):
        self.store.record_message("u1", "t1", "角色设计", now=1000)
        self.store.record_answer("u1", "t1", "风元素角色 100% 完成", now=1100)
        self.store.record_message("u1", "t2", "任务攻略", now=2000)
        self.store.record_answer("u1", "t2", "a_b 特殊标记", now=2100)
        self.store.record_message("u2", "t3", "角色设计", now=3000)

        # 隔离：各自只看自己的会话
        self.assertEqual(
            [s["thread_id"] for s in self.store.list_sessions("u1")], ["t2", "t1"]
        )
        self.assertEqual(
            [s["thread_id"] for s in self.store.list_sessions("u2")], ["t3"]
        )

        # 按标题/预览搜索
        hits = self.store.list_sessions("u1", query="角色设计")
        self.assertEqual([s["thread_id"] for s in hits], ["t1"])
        hits = self.store.list_sessions("u1", query="任务攻略")
        self.assertEqual([s["thread_id"] for s in hits], ["t2"])

        # 按助手回答正文搜索，且用户 u2 不会搜到 u1 的消息
        self.assertEqual(
            [s["thread_id"] for s in self.store.list_sessions("u1", query="风元素")],
            ["t1"],
        )
        self.assertEqual(self.store.list_sessions("u2", query="风元素"), [])

        # % 与 _ 作为字面量匹配
        self.assertEqual(
            [s["thread_id"] for s in self.store.list_sessions("u1", query="100%")],
            ["t1"],
        )
        self.assertEqual(self.store.list_sessions("u1", query="50%"), [])
        self.assertEqual(
            [s["thread_id"] for s in self.store.list_sessions("u1", query="%")],
            ["t1"],
        )
        self.assertEqual(
            [s["thread_id"] for s in self.store.list_sessions("u1", query="a_b")],
            ["t2"],
        )
        self.assertEqual(self.store.list_sessions("u1", query="aXb"), [])
        self.assertEqual(self.store.list_sessions("u1", query="\\"), [])

    def test_list_pagination(self):
        for index in range(4):
            self.store.record_message("u1", f"t{index}", f"问题{index}", now=1000 + index)
        all_rows = self.store.list_sessions("u1")
        self.assertEqual([s["thread_id"] for s in all_rows], ["t3", "t2", "t1", "t0"])
        page = self.store.list_sessions("u1", limit=2, offset=1)
        self.assertEqual([s["thread_id"] for s in page], ["t2", "t1"])

    def test_delete_answers_for_latest_turn(self):
        self.store.record_message("u1", "t1", "第一问", now=1)
        self.store.record_answer("u1", "t1", "第一答", now=2)
        self.store.record_message("u1", "t1", "第二问", now=3)
        self.store.record_answer("u1", "t1", "第二答", now=4)
        self.store.record_message("u2", "t2", "别家问", now=5)
        self.store.record_answer("u2", "t2", "别家答", now=6)

        removed = self.store.delete_answers_for_latest_turn("u1", "t1")
        self.assertEqual(removed, 1)
        self.assertEqual(self.store.list_sessions("u1", query="第一答")[0]["thread_id"], "t1")
        self.assertEqual(self.store.list_sessions("u1", query="第二答"), [])
        # 其他用户的消息索引不受影响
        self.assertEqual(
            [s["thread_id"] for s in self.store.list_sessions("u2", query="别家答")],
            ["t2"],
        )
        # 非归属用户调用无副作用
        self.assertEqual(self.store.delete_answers_for_latest_turn("u2", "t1"), 0)
        self.assertEqual(
            len(self.store.list_sessions("u1", query="第一答")), 1
        )

    def test_delete_session_removes_messages_and_summary(self):
        self.store.record_message("u1", "t1", "问题")
        self.store.record_answer("u1", "t1", "独有关键词")
        self.store.save_summary("u1", "t1", "摘要", covered_count=2)
        self.assertTrue(self.store.delete_session("u1", "t1"))
        self.assertEqual(self.store.list_sessions("u1", query="独有关键词"), [])
        self.assertIsNone(self.store.get_summary("u1", "t1"))
        con = sqlite3.connect(str(self.db_path))
        count = con.execute(
            "SELECT COUNT(*) FROM session_messages WHERE thread_id = 't1'"
        ).fetchone()[0]
        con.close()
        self.assertEqual(count, 0)

    def test_summaries_isolated_and_upsert(self):
        self.assertIsNone(self.store.get_summary("u1", "t1"))
        self.store.save_summary("u1", "t1", "第一版", covered_count=1, model="m1")
        record = self.store.get_summary("u1", "t1")
        self.assertEqual(record["summary"], "第一版")
        self.assertEqual(record["covered_count"], 1)
        self.assertEqual(record["model"], "m1")
        self.assertIsNone(self.store.get_summary("u2", "t1"))
        self.store.save_summary("u1", "t1", "第二版", covered_count=3, model="m2")
        record = self.store.get_summary("u1", "t1")
        self.assertEqual(record["summary"], "第二版")
        self.assertEqual(record["covered_count"], 3)

    def test_backfill_only_for_current_user(self):
        con = sqlite3.connect(str(self.db_path))
        con.execute("CREATE TABLE checkpoints (thread_id TEXT)")
        # checkpoint 用「用户 + 会话」复合键：回填只能看到自己前缀下的键。
        con.executemany(
            "INSERT INTO checkpoints VALUES (?)",
            [("u1::old-a",), ("u1::old-b",), ("u1::no-history",), ("u2::other",)],
        )
        con.commit()
        con.close()

        def describe(user_id: str, thread_id: str):
            if thread_id == "no-history":
                return None
            return {
                "title": f"标题-{thread_id}",
                "preview": f"预览-{thread_id}",
                "created_at": 10,
                "updated_at": 20,
            }

        self.assertEqual(self.store.backfill(describe, "u1"), 2)
        # u2 的 checkpoint 不属于 u1，回填时看不见
        self.assertEqual(self.store.backfill(describe, "u2"), 1)
        self.assertEqual(
            {s["thread_id"] for s in self.store.list_sessions("u1")},
            {"old-a", "old-b"},
        )
        self.assertEqual(
            {s["thread_id"] for s in self.store.list_sessions("u2")},
            {"other"},
        )

        histories = {
            "old-a": [
                {"role": "user", "content": "旧提问", "timestamp": 100},
                {"role": "assistant", "content": "旧回答正文", "timestamp": 101},
            ]
        }
        inserted = self.store.backfill_messages(
            "u1", lambda uid, tid: histories.get(tid, [])
        )
        self.assertEqual(inserted, 2)
        self.assertEqual(
            [s["thread_id"] for s in self.store.list_sessions("u1", query="旧回答正文")],
            ["old-a"],
        )
        # 已有索引的会话不再重复回填
        self.assertEqual(
            self.store.backfill_messages("u1", lambda uid, tid: histories.get(tid, [])), 0
        )
        # 其他用户缺少索引也不会回填不属于他的会话
        self.assertEqual(
            self.store.backfill_messages("u2", lambda uid, tid: histories.get(tid, [])), 0
        )


class TimestampHelpersTests(unittest.TestCase):
    def test_stamp_and_parse(self):
        from langchain_core.messages import AIMessage

        message = AIMessage(content="回答")
        stamped = stamp_message_time(message, timestamp=123456)
        self.assertEqual(message_timestamp(stamped), 123456)
        self.assertEqual(message_timestamp(message), None)
        # 已有时间戳保持幂等
        again = stamp_message_time(stamped, timestamp=999)
        self.assertEqual(message_timestamp(again), 123456)

    def test_parse_timestamp_formats(self):
        self.assertEqual(parse_timestamp(1700000000), 1700000000000)
        self.assertEqual(parse_timestamp(1700000000000), 1700000000000)
        self.assertEqual(parse_timestamp("1970-01-01T00:00:01Z"), 1000)
        self.assertIsInstance(parse_timestamp("not-a-date"), int)

    def test_describe_from_history(self):
        history = [
            {"role": "user", "content": "第一问", "timestamp": 100},
            {"role": "assistant", "content": "回答"},
            {"role": "user", "content": "最后追问", "timestamp": 200},
        ]
        info = describe_from_history(history, timestamp="1970-01-01T00:00:01Z")
        self.assertEqual(info["title"], "第一问")
        self.assertEqual(info["preview"], "最后追问")
        self.assertEqual(info["created_at"], 100)
        self.assertEqual(info["updated_at"], 1000)
        self.assertIsNone(describe_from_history([{"role": "assistant", "content": "x"}]))

    def test_title_preview_lengths(self):
        self.assertEqual(make_title("  a   b  "), "a b")
        self.assertEqual(make_title(""), "")
        self.assertTrue(make_title("字" * 30).endswith("…"))
        self.assertTrue(make_preview("字" * 50).endswith("…"))


if __name__ == "__main__":
    unittest.main()
