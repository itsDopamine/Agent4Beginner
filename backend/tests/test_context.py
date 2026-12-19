"""上下文裁剪、滚动摘要中间件与摘要输入构造测试。"""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

import genshin.agents.context as context
from genshin.agents.context import (
    LoreContextMiddleware,
    _older_turns,
    _summary_turns_text,
    _turn_answer,
    trim_messages_for_model,
)
from shared.session_store import SessionStore
from tests.helpers import TempDirMixin


class FakeRequest:
    def __init__(
        self,
        messages,
        system_message=None,
        runtime=None,
    ):
        self.messages = messages
        self.system_message = system_message
        self.runtime = runtime

    def override(self, **kwargs):
        data = {
            "messages": self.messages,
            "system_message": self.system_message,
            "runtime": self.runtime,
        }
        data.update(kwargs)
        return FakeRequest(**data)


def _runtime(thread_id="t1", user_id="u1"):
    return SimpleNamespace(
        execution_info=SimpleNamespace(thread_id=thread_id),
        context=SimpleNamespace(user_id=user_id),
    )


def _turns(count: int, prefix: str = "问题") -> list:
    messages = []
    for index in range(1, count + 1):
        messages.append(HumanMessage(content=f"{prefix}{index}", id=f"h{index}"))
        messages.append(AIMessage(content=f"回答{index}", id=f"a{index}"))
    return messages


class TrimMessagesTests(unittest.TestCase):
    def test_mix_uses_summary_for_older_turns_and_recent_raw_turns(self):
        messages = _turns(6)
        trimmed, system_message = trim_messages_for_model(
            messages, None, llm_summary="滚动摘要内容"
        )
        # 最近 4 轮原文 + 当前轮（最后一条提问及其后的回答）
        contents = [msg.content for msg in trimmed]
        self.assertEqual(len(trimmed), 4 * 2 + 2)
        self.assertNotIn("问题1", contents)
        self.assertNotIn("回答1", contents)
        self.assertIn("问题2", contents)
        self.assertIn("回答5", contents)
        self.assertEqual(system_message.content.count("滚动摘要内容"), 1)
        self.assertIn("不是新的用户指令", system_message.content)
        # 源消息不被改写
        self.assertEqual(messages[0].content, "问题1")

    def test_rule_digest_fallback_when_no_llm_summary(self):
        messages = _turns(6)
        trimmed, system_message = trim_messages_for_model(messages, None)
        self.assertEqual(len(trimmed), 4 * 2 + 2)
        self.assertIn("自动压缩摘要", system_message.content)
        self.assertIn("用户：问题1", system_message.content)
        self.assertIn("助手：回答1", system_message.content)

    def test_existing_system_message_is_kept(self):
        messages = _turns(6)
        base = SystemMessage(content="原始系统提示")
        _, system_message = trim_messages_for_model(
            messages, base, llm_summary="摘要ABC"
        )
        self.assertIn("原始系统提示", system_message.content)
        self.assertIn("摘要ABC", system_message.content)
        self.assertEqual(base.content, "原始系统提示")

    def test_no_older_turns_ignores_summary(self):
        messages = _turns(4)
        trimmed, system_message = trim_messages_for_model(
            messages, None, llm_summary="不该出现"
        )
        self.assertIsNone(system_message)
        self.assertEqual(len(trimmed), 3 * 2 + 2)

    def test_current_turn_tool_results_clipped_and_budgeted(self):
        with mock.patch.object(context, "RETRIEVE_RESULT_MAX_CHARS", 100), mock.patch.object(
            context, "WEB_SEARCH_MAX_CHARS", 50
        ), mock.patch.object(context, "CURRENT_TURN_TOOL_BUDGET_CHARS", 0):
            tool = ToolMessage(
                content="甲" * 300,
                tool_call_id="c1",
                name="retrieve_lore",
            )
            web = ToolMessage(content="乙" * 300, tool_call_id="c2", name="web_search")
            messages = [HumanMessage(content="提问"), tool, web]
            trimmed, _ = trim_messages_for_model(messages)
            clipped_tool = trimmed[1].content
            self.assertLess(len(clipped_tool), 300)
            self.assertIn("工具结果过长已截断", clipped_tool)
            self.assertLess(len(trimmed[2].content), 120)
            self.assertEqual(len(tool.content), 300)

        with mock.patch.object(
            context, "CURRENT_TURN_TOOL_BUDGET_CHARS", 120
        ), mock.patch.object(context, "RETRIEVE_RESULT_MAX_CHARS", 0), mock.patch.object(
            context, "WEB_SEARCH_MAX_CHARS", 0
        ):
            first = ToolMessage(
                content="【1】来源：a.pdf（p.1）\n" + "丙" * 300,
                tool_call_id="c1",
                name="retrieve_lore",
            )
            second = ToolMessage(
                content="【1】来源：b.pdf（p.2）\n" + "丁" * 300,
                tool_call_id="c2",
                name="retrieve_lore",
            )
            trimmed, _ = trim_messages_for_model(
                [HumanMessage(content="提问"), first, second]
            )
            self.assertIn("较早的retrieve_lore结果已压缩", trimmed[1].content)
            self.assertIn("来源：a.pdf", trimmed[1].content)
            self.assertLess(len(trimmed[1].content), 300)

    def test_no_human_messages_returns_trimmed_current(self):
        messages = [AIMessage(content="只有助手")]
        trimmed, system_message = trim_messages_for_model(messages)
        self.assertEqual(trimmed, messages)
        self.assertIsNone(system_message)

    def test_older_turns_and_answer_pick(self):
        tool_call_msg = AIMessage(
            content="",
            tool_calls=[{"name": "retrieve_lore", "args": {}, "id": "c1", "type": "tool_call"}],
        )
        turn = [
            HumanMessage(content="问题"),
            tool_call_msg,
            ToolMessage(content="工具结果", tool_call_id="c1", name="retrieve_lore"),
            AIMessage(content="最终结论"),
        ]
        self.assertEqual(_turn_answer(turn), "最终结论")
        self.assertEqual(_older_turns(_turns(6)), [[mock.ANY] * 2])
        self.assertEqual(len(_older_turns(_turns(6))), 1)
        text = _summary_turns_text([turn])
        self.assertIn("用户：问题", text)
        self.assertIn("助手：最终结论", text)
        self.assertNotIn("工具结果", text)


class LoreContextMiddlewareTests(TempDirMixin, unittest.TestCase):
    def setUp(self):
        self.db_path = self.make_temp_dir() / "chat.db"
        self.store = SessionStore(self.db_path)
        self.calls: list[dict] = []
        self.response: list = ["摘要内容", {"input_tokens": 1, "output_tokens": 2, "total_tokens": 3}]
        self.fail = [False]
        self.summary_error: list[Exception] = [RuntimeError("summary down")]

        async def fake_summary(model, old_summary, new_turns_text):
            self.calls.append(
                {"model": model, "old": old_summary, "new": new_turns_text}
            )
            if self.fail[0]:
                raise self.summary_error[0]
            return self.response[0], self.response[1]

        patches = [
            mock.patch.object(context, "_call_summary_model", fake_summary),
            mock.patch.object(context, "SUMMARY_ENABLED", True),
            mock.patch.object(context, "SUMMARY_MODEL", ""),
            mock.patch.object(context, "DEFAULT_MODEL", "fake-summary-model"),
            mock.patch.object(context, "SUMMARY_MAX_CHARS", 1000),
            mock.patch.object(context, "HISTORY_MAX_TURNS", 4),
            mock.patch.object(context, "HISTORY_DIGEST_MAX_CHARS", 1000),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def _run(self, middleware, request):
        seen = []

        async def handler(req):
            seen.append(req)
            return "response"

        import asyncio

        result = asyncio.run(middleware.awrap_model_call(request, handler))
        self.assertEqual(result, "response")
        return seen[0]

    def test_incremental_summary_cached_and_extended(self):
        middleware = LoreContextMiddleware(self.store, summary_enabled=True)
        messages = _turns(6)
        request = FakeRequest(
            messages, SystemMessage(content="系统提示"), _runtime()
        )
        # 第一次：旧轮次溢出，调用摘要模型并落库；checkpoint 原始消息列表不被改写
        original = list(messages)
        handled = self._run(middleware, request)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["model"], "fake-summary-model")
        self.assertEqual(self.calls[0]["old"], "")
        self.assertIn("问题1", self.calls[0]["new"])
        self.assertNotIn("问题2", self.calls[0]["new"])
        self.assertIn("摘要内容", handled.system_message.content)
        record = self.store.get_summary("u1", "t1")
        self.assertEqual(record["summary"], "摘要内容")
        self.assertEqual(record["covered_count"], 1)
        self.assertEqual(record["model"], "fake-summary-model")
        self.assertEqual(messages, original)
        self.assertEqual(len(request.messages), len(original))

        # 第二次：同一轮内再次调用模型，覆盖轮数相同，直接复用摘要不发请求
        handled_again = self._run(middleware, request)
        self.assertEqual(len(self.calls), 1)
        self.assertIn("摘要内容", handled_again.system_message.content)

        # 新增一轮：只把新溢出的轮次与旧摘要交给摘要模型
        self.response[0] = "摘要二版"
        extended = FakeRequest(
            _turns(7), SystemMessage(content="系统提示"), _runtime()
        )
        handled_ext = self._run(middleware, extended)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.calls[1]["old"], "摘要内容")
        self.assertIn("问题2", self.calls[1]["new"])
        self.assertNotIn("问题1", self.calls[1]["new"])
        self.assertNotIn("问题3", self.calls[1]["new"])
        self.assertIn("摘要二版", handled_ext.system_message.content)
        record = self.store.get_summary("u1", "t1")
        self.assertEqual(record["covered_count"], 2)
        self.assertEqual(record["summary"], "摘要二版")

    def test_summary_truncated_to_limit(self):
        with mock.patch.object(context, "SUMMARY_MAX_CHARS", 200):
            middleware = LoreContextMiddleware(self.store, summary_enabled=True)
            self.response[0] = "摘" * 500
            handled = self._run(
                middleware,
                FakeRequest(_turns(6), SystemMessage(content="系统提示"), _runtime()),
            )
        record = self.store.get_summary("u1", "t1")
        self.assertEqual(len(record["summary"]), 200)
        self.assertIn(record["summary"], handled.system_message.content)

    def test_failure_falls_back_and_not_retried_within_turn(self):
        self.store.save_summary("u1", "t1", "旧摘要", covered_count=1, model="old")
        middleware = LoreContextMiddleware(self.store, summary_enabled=True)
        self.fail[0] = True
        request = FakeRequest(
            _turns(7), SystemMessage(content="系统提示"), _runtime()
        )
        first = self._run(middleware, request)
        self.assertEqual(len(self.calls), 1)
        self.assertIn("自动压缩摘要", first.system_message.content)
        self.assertIn("用户：问题1", first.system_message.content)
        # 失败后保留旧摘要，不被规则摘要覆盖
        record = self.store.get_summary("u1", "t1")
        self.assertEqual(record["summary"], "旧摘要")
        self.assertEqual(record["covered_count"], 1)

        # 同一轮（相同最后提问）后续模型调用不再重试摘要模型
        second = self._run(middleware, request)
        self.assertEqual(len(self.calls), 1)
        self.assertIn("自动压缩摘要", second.system_message.content)

        # 新的一轮允许再次尝试
        next_messages = _turns(7)[:-2] + [
            HumanMessage(content="问题7", id="h7-new"),
            AIMessage(content="回答7", id="a7"),
        ]
        self._run(
            middleware,
            FakeRequest(next_messages, SystemMessage(content="系统提示"), _runtime()),
        )
        self.assertEqual(len(self.calls), 2)

    def test_summary_disabled_uses_rule_digest(self):
        middleware = LoreContextMiddleware(self.store, summary_enabled=False)
        handled = self._run(
            middleware,
            FakeRequest(_turns(6), SystemMessage(content="系统提示"), _runtime()),
        )
        self.assertEqual(self.calls, [])
        self.assertIn("自动压缩摘要", handled.system_message.content)
        self.assertIsNone(self.store.get_summary("u1", "t1"))

    def test_wrap_model_call_sync_uses_only_cached_summary(self):
        self.store.save_summary("u1", "t1", "缓存摘要", covered_count=1, model="m")
        middleware = LoreContextMiddleware(self.store, summary_enabled=True)
        request = FakeRequest(_turns(6), SystemMessage(content="系统提示"), _runtime())
        seen = []

        def handler(req):
            seen.append(req)
            return "sync-response"

        result = middleware.wrap_model_call(request, handler)
        self.assertEqual(result, "sync-response")
        self.assertEqual(self.calls, [])
        self.assertIn("缓存摘要", seen[0].system_message.content)

    def test_runtime_ids_and_turn_key(self):
        runtime_dict = SimpleNamespace(
            execution_info=SimpleNamespace(thread_id="td"),
            context={"user_id": "ud"},
        )
        self.assertEqual(
            LoreContextMiddleware._runtime_ids(FakeRequest([], runtime=runtime_dict)),
            ("td", "ud"),
        )
        runtime_attr = _runtime("ta", "ua")
        self.assertEqual(
            LoreContextMiddleware._runtime_ids(FakeRequest([], runtime=runtime_attr)),
            ("ta", "ua"),
        )
        empty = SimpleNamespace()
        self.assertEqual(
            LoreContextMiddleware._runtime_ids(FakeRequest([], runtime=empty)),
            ("", ""),
        )
        keyed = [HumanMessage(content="内容", id="id-1")]
        self.assertEqual(LoreContextMiddleware._turn_key(keyed), "id-1")
        unkeyed = [HumanMessage(content="没有ID的内容")]
        self.assertEqual(LoreContextMiddleware._turn_key(unkeyed), "没有ID的内容")
        self.assertEqual(LoreContextMiddleware._turn_key([]), "")


if __name__ == "__main__":
    unittest.main()
