"""原神 Agent 运行时测试：事件流、取消、重新生成、调用上限与模型缓存。"""

from __future__ import annotations

import asyncio
import json
import threading
import time
import unittest
from unittest import mock

import httpx
import openai
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

import genshin.agents.genshin_lore as gl
from genshin.agents.genshin_lore import (
    _friendly_model_error,
    _is_limit_notice,
    _normalize_web_sources,
    _summarize_tool_result,
)
from shared.session_store import SessionStore
from tests.helpers import (
    EchoModel,
    FailingModel,
    SlowStreamModel,
    TempDirMixin,
    ToolCallModel,
    fake_retrieve_lore_tool,
    make_checkpointer,
)


async def _collect(agen) -> list[tuple[str, dict]]:
    return [event async for event in agen]


class AgentRuntimeTests(TempDirMixin, unittest.TestCase):
    def setUp(self):
        self.tmp = self.make_temp_dir()
        self.db_path = self.tmp / "db.sqlite"
        self.con, self.saver = make_checkpointer(self.db_path)
        self.addCleanup(self.con.close)
        self.store = SessionStore(self.db_path)
        patchers = [
            mock.patch.object(gl, "checkpointer", self.saver),
            mock.patch.object(gl, "session_store", self.store),
            mock.patch.object(gl, "_agents", {}),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def _agent(self, model, name: str = "test-model", **limits):
        with mock.patch.multiple(
            gl,
            **{
                "MAX_TOOL_CALLS_PER_TURN": limits.get(
                    "tool_calls", gl.MAX_TOOL_CALLS_PER_TURN
                ),
                "MAX_MODEL_CALLS_PER_TURN": limits.get(
                    "model_calls", gl.MAX_MODEL_CALLS_PER_TURN
                ),
                "retrieve_lore": limits.get("retrieve_lore", gl.retrieve_lore),
            },
        ):
            agent = gl._build_agent(model, saver=self.saver, store=self.store)
        gl._agents[name] = agent
        return agent

    def test_happy_path_streams_text_and_records_history(self):
        model = EchoModel(reply="考据结论：风神是巴巴托斯。")
        agent = self._agent(model, "echo")
        self.store.record_message("u1", "t1", "风神是谁")

        async def scenario():
            events = await _collect(
                gl.stream_events("u1", "风神是谁", "t1", model="echo")
            )
            state = await agent.aget_state({"configurable": {"thread_id": "t1"}})
            return events, state

        events, state = asyncio.run(scenario())
        text = "".join(data["delta"] for event, data in events if event == "text")
        self.assertEqual(text, "考据结论：风神是巴巴托斯。")
        self.assertEqual(events[-1][0], "done")
        self.assertEqual(events[-1][1], {"thread_id": "t1"})
        self.assertNotIn("error", [event for event, _ in events])

        messages = state.values["messages"]
        self.assertEqual([type(m).__name__ for m in messages], ["HumanMessage", "AIMessage"])
        self.assertIn("created_at", messages[0].additional_kwargs)
        self.assertIn("created_at", messages[1].additional_kwargs)

        history = gl.get_messages("t1")
        self.assertEqual([item["role"] for item in history], ["user", "assistant"])
        self.assertEqual(history[0]["content"], "风神是谁")
        self.assertEqual(history[1]["content"], "考据结论：风神是巴巴托斯。")
        self.assertIsInstance(history[1]["timestamp"], int)

        # 回答写入消息索引，可用于搜索
        hits = self.store.list_sessions("u1", query="巴巴托斯")
        self.assertEqual([item["thread_id"] for item in hits], ["t1"])

    def test_usage_event_and_token_accumulation(self):
        model = EchoModel(
            reply="带用量的回答",
            usage={"input_tokens": 12, "output_tokens": 8, "total_tokens": 20},
        )
        self._agent(model, "usage-model")
        self.store.record_message("u1", "t-usage", "用量问题")

        async def scenario():
            return await _collect(
                gl.stream_events("u1", "用量问题", "t-usage", model="usage-model")
            )

        events = asyncio.run(scenario())
        usage_events = [data for event, data in events if event == "usage"]
        self.assertTrue(usage_events, f"未收到 usage 事件: {events}")
        last = usage_events[-1]
        self.assertEqual(last["input_tokens"], 12)
        self.assertEqual(last["output_tokens"], 8)
        self.assertEqual(last["total_tokens"], 20)
        self.assertEqual(last["calls"], 1)

    def test_regenerate_resets_tail_and_reuses_user_message(self):
        model = EchoModel()
        agent = self._agent(model, "echo")
        self.store.record_message("u1", "t-reg", "原问题")
        config = {"configurable": {"thread_id": "t-reg"}}

        async def scenario():
            first = await _collect(
                gl.stream_events("u1", "原问题", "t-reg", model="echo")
            )
            before = await agent.aget_state(config)
            await gl.reset_tail_for_regenerate("t-reg", "echo")
            self.store.delete_answers_for_latest_turn("u1", "t-reg")
            mid = await agent.aget_state(config)
            # 尾部为空时重复调用是安全的 no-op
            await gl.reset_tail_for_regenerate("t-reg", "echo")
            second = await _collect(
                gl.stream_events(
                    "u1", None, "t-reg", model="echo", regenerate=True
                )
            )
            after = await agent.aget_state(config)
            with self.assertRaises(ValueError):
                await gl.reset_tail_for_regenerate("never-asked", "echo")
            return first, before, mid, second, after

        first, before, mid, second, after = asyncio.run(scenario())
        self.assertEqual(
            "".join(d["delta"] for e, d in first if e == "text"), "回复1: 共2条"
        )
        self.assertEqual(len(before.values["messages"]), 2)
        mid_messages = mid.values["messages"]
        self.assertEqual([type(m).__name__ for m in mid_messages], ["HumanMessage"])
        self.assertEqual(mid_messages[0].content, "原问题")
        self.assertEqual(
            "".join(d["delta"] for e, d in second if e == "text"), "回复2: 共2条"
        )
        after_messages = after.values["messages"]
        self.assertEqual(len(after_messages), 2)
        self.assertEqual([type(m).__name__ for m in after_messages], ["HumanMessage", "AIMessage"])
        self.assertEqual(after_messages[0].content, "原问题")
        self.assertEqual(after_messages[1].content, "回复2: 共2条")
        history = gl.get_messages("t-reg")
        self.assertEqual([item["role"] for item in history], ["user", "assistant"])
        self.assertEqual(history[1]["content"], "回复2: 共2条")
        # 本轮只保留新的助手回答索引
        self.assertEqual(self.store.list_sessions("u1", query="回复1"), [])
        self.assertEqual(
            [s["thread_id"] for s in self.store.list_sessions("u1", query="回复2")],
            ["t-reg"],
        )

    def test_tool_events_and_sources_from_artifact(self):
        tool_calls: list[dict] = []
        fake_tool = fake_retrieve_lore_tool(tool_calls)
        model = ToolCallModel(mode="once")
        self._agent(
            model,
            "tool-ok",
            tool_calls=4,
            model_calls=4,
            retrieve_lore=fake_tool,
        )
        self.store.record_message("u1", "t-tool", "问个考据问题")

        async def scenario():
            return await _collect(
                gl.stream_events("u1", "问个考据问题", "t-tool", model="tool-ok")
            )

        events = asyncio.run(scenario())
        tool_starts = [data for event, data in events if event == "tool_start"]
        tool_ends = [data for event, data in events if event == "tool_end"]
        self.assertEqual(len(tool_starts), 1)
        self.assertEqual(tool_starts[0]["name"], "retrieve_lore")
        self.assertEqual(tool_starts[0]["query"], "测试检索")
        self.assertEqual(len(tool_ends), 1)
        end = tool_ends[0]
        self.assertEqual(end["status"], "done")
        self.assertEqual(end["summary"], "命中 1 条资料")
        self.assertEqual(end["sources"][0]["source"], "测试.pdf")
        self.assertEqual(end["sources"][0]["snippet"], "测试资料正文")
        self.assertEqual(tool_calls, [{"query": "测试检索"}])
        text = "".join(data["delta"] for event, data in events if event == "text")
        self.assertEqual(text, "最终回答：已有资料足够")
        self.assertEqual(events[-1][0], "done")

        history = gl.get_messages("t-tool")
        self.assertEqual(len(history), 2)
        steps = history[1]["steps"]
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0]["status"], "done")
        self.assertEqual(steps[0]["sources"][0]["snippet"], "测试资料正文")

    def test_model_call_limit_emits_chinese_notice_and_hides_notice_in_history(self):
        fake_tool = fake_retrieve_lore_tool()
        model = ToolCallModel(mode="always_tool")
        agent = self._agent(
            model, "model-limit", tool_calls=4, model_calls=1, retrieve_lore=fake_tool
        )
        self.store.record_message("u1", "t-ml", "触发模型上限的问题")

        async def scenario():
            events = await _collect(
                gl.stream_events(
                    "u1", "触发模型上限的问题", "t-ml", model="model-limit"
                )
            )
            state = await agent.aget_state({"configurable": {"thread_id": "t-ml"}})
            return events, state

        events, state = asyncio.run(scenario())
        self.assertEqual(events[-1][0], "done")
        text = "".join(data["delta"] for event, data in events if event == "text")
        self.assertIn("已达到本轮模型调用上限", text)
        last_message = state.values["messages"][-1]
        self.assertTrue(_is_limit_notice(last_message.content))
        history = gl.get_messages("t-ml")
        self.assertNotIn("Model call limits exceeded", json.dumps(history, ensure_ascii=False))
        self.assertEqual(history[0]["role"], "user")

    def test_tool_call_limit_blocks_extra_tools_and_marks_error_step(self):
        tool_calls: list[dict] = []
        fake_tool = fake_retrieve_lore_tool(tool_calls)
        model = ToolCallModel(mode="until_limit_notice")
        self._agent(
            model, "tool-limit", tool_calls=1, model_calls=4, retrieve_lore=fake_tool
        )
        self.store.record_message("u1", "t-tl", "触发工具上限的问题")

        async def scenario():
            return await _collect(
                gl.stream_events(
                    "u1", "触发工具上限的问题", "t-tl", model="tool-limit"
                )
            )

        events = asyncio.run(scenario())
        tool_starts = [data for event, data in events if event == "tool_start"]
        self.assertEqual(len(tool_starts), 1)
        self.assertEqual(len(tool_calls), 1)
        text = "".join(data["delta"] for event, data in events if event == "text")
        self.assertEqual(text, "最终回答：已有资料足够")
        history = gl.get_messages("t-tl")
        steps = history[-1]["steps"]
        self.assertEqual(len(steps), 2)
        self.assertEqual(steps[0]["status"], "done")
        self.assertEqual(steps[1]["status"], "error")
        self.assertEqual(steps[1]["summary"], "已达单轮工具调用上限")

    def test_cancel_cleans_incomplete_tail_and_does_not_index_answer(self):
        model = SlowStreamModel(chunks=["第一段", "第二段", "第三段"], delay=0.3)
        agent = self._agent(model, "slow")
        self.store.record_message("u1", "t-cancel", "长问题")

        async def scenario():
            got_first = asyncio.Event()

            async def consume():
                async for event, _ in gl.stream_events(
                    "u1", "长问题", "t-cancel", model="slow"
                ):
                    if event == "text":
                        got_first.set()

            task = asyncio.create_task(consume())
            await asyncio.wait_for(got_first.wait(), timeout=5)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            state = await agent.aget_state({"configurable": {"thread_id": "t-cancel"}})
            return state

        state = asyncio.run(scenario())
        messages = state.values["messages"]
        self.assertEqual([type(m).__name__ for m in messages], ["HumanMessage"])
        self.assertEqual(messages[0].content, "长问题")
        history = gl.get_messages("t-cancel")
        self.assertEqual([item["role"] for item in history], ["user"])
        # 停止后的半截回答不写入消息索引
        self.assertEqual(self.store.list_sessions("u1", query="第一段"), [])

    def test_stream_timeout_yields_error(self):
        model = SlowStreamModel(chunks=["一", "二"], delay=1.0)
        self._agent(model, "slow-timeout")
        self.store.record_message("u1", "t-timeout", "很慢的问题")

        async def scenario():
            with mock.patch.object(gl, "STREAM_TIMEOUT", 0.15):
                return await _collect(
                    gl.stream_events(
                        "u1", "很慢的问题", "t-timeout", model="slow-timeout"
                    )
                )

        events = asyncio.run(scenario())
        errors = [data for event, data in events if event == "error"]
        self.assertEqual(errors, [{"message": "模型响应超时，请稍后重试。"}])
        self.assertNotIn("done", [event for event, _ in events])

    def test_model_connection_error_maps_to_friendly_message(self):
        model = FailingModel(error_kind="connection")
        self._agent(model, "failing")
        self.store.record_message("u1", "t-fail", "会失败的问题")

        async def scenario():
            return await _collect(
                gl.stream_events("u1", "会失败的问题", "t-fail", model="failing")
            )

        events = asyncio.run(scenario())
        errors = [data for event, data in events if event == "error"]
        self.assertEqual(
            errors, [{"message": "模型服务连接失败，请检查网络后重试。"}]
        )
        self.assertNotIn("done", [event for event, _ in events])
        # 失败不写助手回答索引
        self.assertEqual(self.store.list_sessions("u1", query="考据失败"), [])


class HelperFunctionTests(unittest.TestCase):
    def test_friendly_model_errors(self):
        self.assertEqual(
            _friendly_model_error(TimeoutError("x")), "模型响应超时，请稍后重试。"
        )
        self.assertEqual(
            _friendly_model_error(httpx.ReadTimeout("x")),
            "模型响应超时，请稍后重试。",
        )

        class StatusError(Exception):
            def __init__(self, status_code):
                super().__init__("error")
                self.status_code = status_code

        self.assertEqual(
            _friendly_model_error(StatusError(429)),
            "模型限流或额度不足，请稍后重试或切换模型。",
        )
        self.assertEqual(
            _friendly_model_error(StatusError(401)),
            "模型鉴权失败，请检查服务端模型配置。",
        )
        self.assertEqual(
            _friendly_model_error(RuntimeError("insufficient quota")),
            "模型限流或额度不足，请稍后重试或切换模型。",
        )
        self.assertEqual(
            _friendly_model_error(
                openai.APIConnectionError(
                    request=httpx.Request("POST", "https://example.invalid")
                )
            ),
            "模型服务连接失败，请检查网络后重试。",
        )
        self.assertEqual(
            _friendly_model_error(RuntimeError("boom")), "考据失败，请稍后再试。"
        )

    def test_limit_notice_detection(self):
        self.assertTrue(_is_limit_notice("Model call limits exceeded: run limit (1/1)"))
        self.assertTrue(_is_limit_notice("Tool call limit reached"))
        self.assertFalse(_is_limit_notice("正常回答内容"))

    def test_summarize_tool_result_variants(self):
        info = _summarize_tool_result(
            "retrieve_lore",
            "【1】来源：测试.pdf（p.3）\n正文",
            {
                "sources": [
                    {
                        "source": "测试.pdf",
                        "location": "p.3",
                        "doc_type": "pdf",
                        "page": 3,
                        "snippet": "片段",
                    },
                    {"source": "测试.pdf", "location": "p.3", "snippet": "片段"},
                ]
            },
        )
        self.assertEqual(info["status"], "done")
        self.assertEqual(info["summary"], "命中 1 条资料")
        self.assertEqual(len(info["sources"]), 1)
        self.assertEqual(info["sources"][0]["snippet"], "片段")

        # 旧数据无 artifact 时用正则兜底解析来源
        legacy = _summarize_tool_result(
            "retrieve_lore",
            "【1】来源：旧资料.pdf（p.2）\n正文\n【2】来源：关系图.png（人物关系图）\n内容",
        )
        self.assertEqual(legacy["summary"], "命中 2 条资料")
        self.assertEqual(
            legacy["sources"][0], {"source": "旧资料.pdf", "location": "p.2"}
        )
        self.assertEqual(
            legacy["sources"][1], {"source": "关系图.png", "location": "人物关系图"}
        )

        web = _summarize_tool_result(
            "web_search",
            "搜索：结果总数 2 结果: []",
            {
                "sources": [
                    {"source": "标题", "location": "https://x", "url": "https://x", "snippet": "摘要"}
                ]
            },
        )
        self.assertEqual(web["summary"], "网络搜索返回 2 条结果")
        self.assertEqual(web["sources"][0]["url"], "https://x")

        failed = _summarize_tool_result("web_search", "搜索失败：超时了")
        self.assertEqual(failed["status"], "error")
        self.assertIn("超时了", failed["summary"])

        blocked = _summarize_tool_result(
            "retrieve_lore", "Tool call limit exceeded. Do not make additional tool calls."
        )
        self.assertEqual(blocked["status"], "error")
        self.assertEqual(blocked["summary"], "已达单轮工具调用上限")

        unavailable = _summarize_tool_result("retrieve_lore", "知识库暂不可用，请检查")
        self.assertEqual(unavailable["status"], "error")
        self.assertEqual(unavailable["summary"], "资料库暂不可用")

        empty = _summarize_tool_result("retrieve_lore", "知识库中没有相关内容。")
        self.assertEqual(empty["status"], "done")
        self.assertEqual(empty["summary"], "未命中相关资料")

        other = _summarize_tool_result("other_tool", "普通输出内容")
        self.assertEqual(other["summary"], "普通输出内容")
        self.assertEqual(other["sources"], [])

    def test_normalize_web_sources(self):
        raw = json.dumps(
            {
                "results": [
                    {"title": "A", "url": "https://a", "snippet": "  a   b  "},
                    {"title": "A", "url": "https://a", "snippet": "重复"},
                    {"name": "B", "link": "https://b"},
                    {"title": "", "url": "https://c"},
                    "文本结果 https://d 说明",
                    "没有链接的文本",
                    {"url": "https://e"},
                    {"url": "https://f"},
                ]
            },
            ensure_ascii=False,
        )
        sources = _normalize_web_sources(raw, limit=5)
        self.assertEqual(len(sources), 5)
        self.assertEqual(sources[0], {"source": "A", "location": "https://a", "snippet": "a b", "url": "https://a"})
        self.assertEqual(sources[1]["url"], "https://b")
        self.assertEqual(sources[2]["url"], "https://c")
        self.assertEqual(sources[3]["url"], "https://d")
        self.assertEqual(_normalize_web_sources(""), [])

    def test_get_agent_caches_under_lock_and_passes_model_kwargs(self):
        constructed: list[dict] = []
        built: list[object] = []

        class FakeChat:
            def __init__(self, **kwargs):
                constructed.append(kwargs)
                time.sleep(0.05)

        def fake_build(chat_model):
            sentinel = object()
            built.append(sentinel)
            return sentinel

        with mock.patch.object(gl, "ChatDashScope", FakeChat), mock.patch.object(
            gl, "_build_agent", fake_build
        ), mock.patch.object(gl, "_agents", {}), mock.patch.object(
            gl, "MODEL_TIMEOUT", 60
        ), mock.patch.object(gl, "MODEL_MAX_RETRIES", 1), mock.patch.object(
            gl, "MODEL_TEMPERATURE", None
        ), mock.patch.object(gl, "MODEL_MAX_TOKENS", None):
            results: list[object] = []

            def worker():
                results.append(gl.get_agent("concurrent-model"))

            threads = [threading.Thread(target=worker) for _ in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(len(constructed), 1)
            self.assertEqual(len(built), 1)
            self.assertTrue(all(result is results[0] for result in results))
            kwargs = constructed[0]
            self.assertEqual(kwargs["model"], "concurrent-model")
            self.assertEqual(kwargs["timeout"], 60)
            self.assertEqual(kwargs["max_retries"], 1)
            self.assertIs(kwargs["stream_usage"], True)
            self.assertIn("base_url", kwargs)
            self.assertIn("api_key", kwargs)
            self.assertNotIn("temperature", kwargs)
            self.assertNotIn("max_tokens", kwargs)

        with mock.patch.object(gl, "ChatDashScope", FakeChat), mock.patch.object(
            gl, "_build_agent", fake_build
        ), mock.patch.object(gl, "_agents", {}), mock.patch.object(
            gl, "MODEL_TEMPERATURE", 0.3
        ), mock.patch.object(gl, "MODEL_MAX_TOKENS", 512):
            gl.get_agent("sampling-model")
            kwargs = constructed[-1]
            self.assertEqual(kwargs["temperature"], 0.3)
            self.assertEqual(kwargs["max_tokens"], 512)

        with mock.patch.object(gl, "DEFAULT_MODEL", ""), mock.patch.object(
            gl, "_agents", {}
        ):
            with self.assertRaises(RuntimeError):
                gl.get_agent(None)


if __name__ == "__main__":
    unittest.main()
