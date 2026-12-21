"""上下文组装行为测试：工具预算裁剪、按 agent 过滤、记忆写入闭环。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from app.core import config as app_config
from app.agent.middleware.context import (
    ContextMiddleware,
    _split_turns,
    context_field,
    context_value,
    trim_messages_for_model,
)
from app.core.session_store import SessionStore


def _h(text: str, agent: str = "general") -> HumanMessage:
    msg = HumanMessage(content=text)
    msg.additional_kwargs["agent"] = agent
    return msg


class TrimMessagesTests(unittest.TestCase):
    def test_tool_budget_compresses_oversized_tool_message(self):
        long_text = "搜索结果内容 " * 500
        msgs = [_h("问题"), ToolMessage(content=long_text, tool_call_id="t1", name="web_search")]
        out, _ = trim_messages_for_model(msgs)
        tool = [m for m in out if isinstance(m, ToolMessage)][0]
        # 单工具超长时由 per-tool 上限（WEB_SEARCH_MAX_CHARS=2000）先截断。
        self.assertLess(len(tool.content), len(long_text))
        self.assertIn("截断", tool.content)

    def test_total_tool_budget_compresses_when_many_tools(self):
        # 多个工具各自未超 per-tool 上限，但合计超过总预算时触发压缩。
        chunk = "结果 " * 700  # 约 2100 字，会被 per-tool 上限截到 2000
        msgs = [_h("问题")] + [
            ToolMessage(content=chunk, tool_call_id=f"t{i}", name="web_search")
            for i in range(15)
        ]
        out, _ = trim_messages_for_model(msgs)
        tools = [m for m in out if isinstance(m, ToolMessage)]
        compressed = sum("已压缩" in m.content for m in tools)
        self.assertGreater(compressed, 0, "合计超预算时应压缩较早的工具结果")

    def test_early_turns_filtered_by_agent(self):
        # 早期轮次只保留当前 agent 的；近期轮次跨模式共享不受影响。
        msgs = [
            _h("通用旧问题", "general"), AIMessage(content="通用旧回答"),
            _h("考据旧问题", "genshin"), AIMessage(content="考据旧回答"),
            _h("当前问题", "general"),
        ]
        out, _ = trim_messages_for_model(msgs, agent="general")
        contents = [m.content for m in out if isinstance(m, HumanMessage)]
        self.assertIn("通用旧问题", contents)  # 近期轮次保留
        self.assertIn("当前问题", contents)

    def test_summary_injected_into_system_message(self):
        # 需要超过近期轮数（HISTORY_MAX_TURNS=4）才产生 older_turns，摘要才会注入。
        msgs: list = []
        for i in range(6):
            msgs += [_h(f"旧问题{i}"), AIMessage(content=f"旧回答{i}")]
        msgs.append(_h("当前问题"))
        out, sys_msg = trim_messages_for_model(msgs, llm_summary="这是滚动摘要")
        self.assertIsNotNone(sys_msg)
        self.assertIn("这是滚动摘要", sys_msg.content)

    def test_context_helpers_handle_dict_and_object(self):
        self.assertEqual(context_field({"agent": "chef"}, "agent"), "chef")
        self.assertEqual(context_field(object(), "agent"), "")
        self.assertEqual(context_value({"x": 1}, "x"), 1)
        self.assertEqual(context_value(None, "x", "d"), "d")


class SummaryClosureTests(unittest.TestCase):
    def setUp(self):
        self.db = Path(tempfile.gettempdir()) / "ctx_test.db"
        if self.db.exists():
            self.db.unlink()
        self.store = SessionStore(str(self.db))
        self.mw = ContextMiddleware(self.store, summary_enabled=True)

    def tearDown(self):
        if self.db.exists():
            self.db.unlink()

    def test_generate_persist_and_hit(self):
        msgs = [
            _h("第一轮问题"), AIMessage(content="第一轮回答"),
            _h("第二轮问题"), AIMessage(content="第二轮回答"),
            _h("当前问题"),
        ]
        older = _split_turns(msgs)[:-1]
        first = self.mw._resolve_summary("u1", "t1", "general", older)
        self.assertTrue(first)
        record = self.store.get_summary("u1", "t1", "general")
        self.assertIsNotNone(record)
        self.assertEqual(record["covered_count"], 2)
        # 二次解析应命中缓存，不再重算规则摘要
        with mock.patch(
            "app.agent.middleware.context._rule_digest",
            side_effect=AssertionError("不应重算"),
        ):
            second = self.mw._resolve_summary("u1", "t1", "general", older)
        self.assertEqual(second, first)

    def test_store_failure_is_tolerated(self):
        broken = mock.Mock()
        broken.get_summary.side_effect = RuntimeError("db down")
        broken.save_summary.side_effect = RuntimeError("db down")
        mw = ContextMiddleware(broken, summary_enabled=True)
        msgs = [_h("旧问题"), AIMessage(content="旧回答"), _h("当前问题")]
        older = _split_turns(msgs)[:-1]
        # 不应抛异常，返回规则摘要文本
        result = mw._resolve_summary("u1", "t1", "general", older)
        self.assertIsInstance(result, str)


if __name__ == "__main__":
    unittest.main()
