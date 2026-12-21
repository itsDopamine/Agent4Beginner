"""基础流式翻译测试：思考/正文/工具/来源/用量对所有模式通用。"""

from __future__ import annotations

import unittest

from langchain.agents.middleware import ModelRequest
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage

from modes.base import BaseMode, ModeConfig, StreamState
from shared.capabilities.middleware import ExtraBodyMiddleware
from shared.capabilities.models import build_extra_body, map_request_params
from shared.capabilities.prompts import build_system_prompt


class _RuntimeStub:
    """translate_chunk 不需要真实 runtime。"""


def _ai_chunk(text: str = "", reasoning: str = "", usage: dict | None = None, msg_id: str = "", finish: str = "") -> AIMessageChunk:
    chunk = AIMessageChunk(content=text, id=msg_id)
    if reasoning:
        chunk.additional_kwargs["reasoning_content"] = reasoning
    if usage:
        chunk.usage_metadata = usage
    if finish:
        chunk.response_metadata["finish_reason"] = finish
    return chunk


def _usage(inp: int, out: int, reasoning: int = 0) -> dict:
    return {
        "input_tokens": inp,
        "output_tokens": out,
        "total_tokens": inp + out,
        "output_token_details": {"reasoning": reasoning},
    }


class TranslateChunkTests(unittest.TestCase):
    def setUp(self):
        self.mode = BaseMode(ModeConfig(key="general", title="通用助手"), _RuntimeStub())

    def test_text_and_thinking_are_both_translated(self):
        state = StreamState()
        events = self.mode.translate_chunk(
            "messages", (_ai_chunk("你好", reasoning="让我想想", msg_id="c1", finish="stop"), {}), state
        )
        kinds = [name for name, _ in events]
        self.assertIn("thinking", kinds)
        self.assertIn("text", kinds)
        payload = dict(events)["thinking"]
        self.assertEqual(payload["delta"], "让我想想")
        self.assertEqual("".join(state.answer_parts), "你好")

    def test_text_streams_per_token_instead_of_one_final_block(self):
        # 最终回答应逐 token 下发，而不是攒到 finish 才一次性吐出整段。
        state = StreamState()
        first = self.mode.translate_chunk(
            "messages", (_ai_chunk("你好", msg_id="s1"), {}), state
        )
        second = self.mode.translate_chunk(
            "messages", (_ai_chunk("，世界", msg_id="s1", finish="stop"), {}), state
        )
        self.assertEqual(dict(first)["text"]["delta"], "你好")
        self.assertEqual(dict(second)["text"]["delta"], "，世界")
        self.assertEqual("".join(state.answer_parts), "你好，世界")

    def test_tool_message_resets_live_streamed_text(self):
        # 工具消息导语若先于工具调用到达会被实时下发，finish 时须 reset 撤回。
        state = StreamState()
        live = self.mode.translate_chunk(
            "messages", (_ai_chunk("我先查一下", msg_id="t1"), {}), state
        )
        self.assertEqual(dict(live)["text"]["delta"], "我先查一下")
        finish = self.mode.translate_chunk(
            "messages", (_ai_chunk("", msg_id="t1", finish="tool_calls"), {}), state
        )
        self.assertIn("reset", [name for name, _ in finish])
        self.assertEqual("".join(state.answer_parts), "")

    def test_one_thinking_group_covers_parallel_tool_starts(self):
        # 一段思考先缓存，首个 tool_start 时作为一个独立批次下发一次；同批第二个工具
        # 沿用同一 batch_id，不重复携带思考，也不把思考塞进某个步骤。
        state = StreamState()
        first = self.mode.translate_chunk(
            "messages", (_ai_chunk("", reasoning="先看看珠海天气", msg_id="c1", finish="tool_calls"), {}), state
        )
        self.assertNotIn("thinking", [name for name, _ in first])

        start1 = self.mode.translate_chunk(
            "tools", {"event": "tool-started", "tool_call_id": "t1",
                      "tool_name": "web_search", "input": {"query": "珠海天气"}}, state
        )
        start2 = self.mode.translate_chunk(
            "tools", {"event": "tool-started", "tool_call_id": "t2",
                      "tool_name": "web_search", "input": {"query": "广东天气"}}, state
        )
        kinds = [name for name, _ in start1] + [name for name, _ in start2]
        self.assertEqual(kinds.count("thought_group"), 1)
        group = dict(start1)["thought_group"]
        self.assertEqual(group["text"], "先看看珠海天气")
        self.assertEqual(dict(start1)["tool_start"]["batch_id"], group["id"])
        self.assertEqual(dict(start2)["tool_start"]["batch_id"], group["id"])
        self.assertNotIn("reasoning", dict(start1)["tool_start"])
        self.assertNotIn("reasoning", dict(start2)["tool_start"])

        # 最终回答的思考伴随正文到达：作为 thinking 下发在正文之前。
        # 缓存策略由后续事件决定归属——工具后思考若还要触发工具，会被下一个
        # tool_start 取走成为新批次；伴随正文时才是"最终回答前思考"。
        final = self.mode.translate_chunk(
            "messages", (_ai_chunk("最终答案", reasoning="整理答案", msg_id="c2", finish="stop"), {}), state
        )
        kinds = [name for name, _ in final]
        self.assertIn("thinking", kinds)
        self.assertIn("text", kinds)
        self.assertLess(kinds.index("thinking"), kinds.index("text"))
        self.assertEqual(dict(final)["thinking"]["delta"], "整理答案")

    def test_thinking_without_tool_flushed_before_text(self):
        # 纯回答：缓存的思考在正文到达前补发，顺序在正文之前。
        state = StreamState()
        events = self.mode.translate_chunk(
            "messages", (_ai_chunk("结论", reasoning="想一想", msg_id="c1", finish="stop"), {}), state
        )
        kinds = [name for name, _ in events]
        self.assertEqual(kinds.index("thinking") < kinds.index("text"), True)

    def test_usage_is_accumulated_with_call_count(self):
        state = StreamState()
        self.mode.translate_chunk(
            "messages", (_ai_chunk("A", usage=_usage(10, 5, 2), msg_id="c1"), {}), state
        )
        events = self.mode.translate_chunk(
            "messages", (_ai_chunk("B", usage=_usage(20, 8, 3), msg_id="c2"), {}), state
        )
        usage = dict(events)["usage"]
        self.assertEqual(usage["input_tokens"], 30)
        self.assertEqual(usage["output_tokens"], 13)
        self.assertEqual(usage["reasoning_tokens"], 5)
        self.assertEqual(usage["calls"], 2)

    def test_tool_start_and_end_carry_sources(self):
        state = StreamState()
        start = self.mode.translate_chunk(
            "tools", {"event": "tool-started", "tool_call_id": "t1",
                      "tool_name": "web_search", "input": {"query": "天气"}}, state
        )
        self.assertEqual(start[0][0], "tool_start")
        self.assertEqual(start[0][1]["query"], "天气")
        # agent 轨迹：完整调用参数随 tool_start 下发，不只留一个 query
        self.assertEqual(start[0][1]["args"], {"query": "天气"})

        class _Output:
            name = "web_search"
            content = "搜索结果正文"
            # 工具自描述摘要与计数，基类通用透传
            artifact = {
                "status": "done",
                "summary": "网络搜索返回 5 条结果",
                "total": 5,
                "shown": 2,
                "sources": [
                    {"source": "新闻", "url": "https://example.com/a", "ref": 1},
                    {"source": "天气", "url": "https://example.com/b", "ref": 2},
                ],
            }

        end = self.mode.translate_chunk(
            "tools", {"event": "tool-finished", "tool_call_id": "t1", "output": _Output()}, state
        )
        self.assertEqual(end[0][0], "tool_end")
        payload = end[0][1]
        self.assertEqual(payload["status"], "done")
        self.assertEqual(len(payload["sources"]), 2)
        # ref 必须随来源透传，前端才能把正文 [n] 精确匹配到来源卡片
        self.assertEqual([s["ref"] for s in payload["sources"]], [1, 2])
        self.assertEqual(payload["total"], 5)
        self.assertEqual(payload["shown"], 2)
        self.assertIn("返回 5 条结果", payload["summary"])
        # agent 轨迹：工具返回原文随 tool_end 下发，供前端展开查看
        self.assertEqual(payload["result"], "搜索结果正文")

    def test_unknown_tool_falls_back_to_plain_text(self):
        # 未知/旧工具没有自描述摘要时，用正文兜底，基类不写死任何工具名
        state = StreamState()

        class _Output:
            name = "custom_tool"
            content = "自定义工具完成"
            artifact = None

        end = self.mode.translate_chunk(
            "tools", {"event": "tool-finished", "tool_call_id": "t2", "output": _Output()}, state
        )
        payload = end[0][1]
        self.assertEqual(payload["status"], "done")
        self.assertEqual(payload["summary"], "自定义工具完成")

    def test_tool_message_text_and_reasoning_defer_to_tool_start(self):
        # deepseek 类模型会在工具消息里同时输出"正文导语+思考+工具调用"。
        # 正文必须作为 note 挂到工具步骤、思考进 thought_group，都不能当最终回答发。
        state = StreamState()
        first = self.mode.translate_chunk(
            "messages", (_ai_chunk("我先查一下", "中文思考", msg_id="a1", finish="tool_calls"), {}), state
        )
        # 工具消息结算时不发 text/thinking，正文与思考暂存
        self.assertNotIn("text", [n for n, _ in first])
        self.assertNotIn("thinking", [n for n, _ in first])

        start = self.mode.translate_chunk(
            "tools", {"event": "tool-started", "tool_call_id": "t1",
                      "tool_name": "web_search", "input": {"query": "天气"}}, state
        )
        kinds = [n for n, _ in start]
        self.assertIn("thought_group", kinds)
        self.assertEqual(dict(start)["thought_group"]["text"], "中文思考")
        tstart = dict(start)["tool_start"]
        self.assertEqual(tstart["note"], "我先查一下")
        self.assertEqual(tstart["batch_id"], dict(start)["thought_group"]["id"])

    def test_final_message_text_and_reasoning_flush_as_answer(self):
        # 最终回答消息（finish=stop）：正文作为 text、思考作为 thinking，顺序正确。
        state = StreamState()
        events = self.mode.translate_chunk(
            "messages", (_ai_chunk("结论", "整理答案", msg_id="a2", finish="stop"), {}), state
        )
        kinds = [n for n, _ in events]
        self.assertLess(kinds.index("thinking"), kinds.index("text"))
        self.assertEqual(dict(events)["text"]["delta"], "结论")
        self.assertEqual(dict(events)["thinking"]["delta"], "整理答案")

    def test_no_reasoning_emits_no_thinking_event(self):
        state = StreamState()
        events = self.mode.translate_chunk(
            "messages", (_ai_chunk("正文", msg_id="c1"), {}), state
        )
        self.assertNotIn("thinking", [name for name, _ in events])


class _CheckpointerStub:
    def __init__(self, messages: list):
        self.messages = messages

    def get(self, _config: dict) -> dict:
        return {"channel_values": {"messages": self.messages}, "ts": 0}


class _RuntimeWithCheckpointer:
    def __init__(self, messages: list):
        self.checkpointer = _CheckpointerStub(messages)


class HistoryTraceTests(unittest.TestCase):
    """历史消息从 checkpoint 还原完整 agent 轨迹，不能只留下工具名和来源。"""

    def _entries(self, messages: list) -> list[dict]:
        mode = BaseMode(
            ModeConfig(key="general", title="通用助手"),
            _RuntimeWithCheckpointer(messages),
        )
        return mode.get_messages("thread")

    def test_restores_args_result_and_note(self):
        entries = self._entries([
            HumanMessage(content="查天气"),
            AIMessage(
                content="我先查珠海",
                tool_calls=[{"name": "web_search", "args": {"query": "珠海天气"}, "id": "t1"}],
            ),
            ToolMessage(content="工具返回正文", tool_call_id="t1", name="web_search"),
            AIMessage(content="最终回答"),
        ])
        assistant = [entry for entry in entries if entry["role"] == "assistant"][-1]
        step = assistant["steps"][0]
        self.assertEqual(step["args"], {"query": "珠海天气"})
        # 调用工具前的模型文字作为说明保留，不混进正文、也不丢掉工具步骤
        self.assertEqual(step["note"], "我先查珠海")
        self.assertEqual(step["result"], "工具返回正文")
        self.assertEqual(assistant["content"], "最终回答")

    def test_one_thinking_batch_covers_parallel_tools(self):
        # 一段思考与它触发的一批工具调用是同一次模型输出：思考只存一次、关联本批全部
        # 工具 id；步骤只带 batch_id，不内嵌思考。不得把思考伪装成某一步的私有说明。
        ai = AIMessage(
            content="",
            tool_calls=[
                {"name": "web_search", "args": {"query": "珠海天气"}, "id": "t1"},
                {"name": "web_search", "args": {"query": "广东天气"}, "id": "t2"},
            ],
        )
        ai.additional_kwargs["reasoning_content"] = "先看看珠海未来一周的天气再决定"
        entries = self._entries([
            HumanMessage(content="查天气"),
            ai,
            ToolMessage(content="结果1", tool_call_id="t1", name="web_search"),
            ToolMessage(content="结果2", tool_call_id="t2", name="web_search"),
            AIMessage(content="最终回答"),
        ])
        assistant = [entry for entry in entries if entry["role"] == "assistant"][-1]
        steps = assistant["steps"]
        self.assertEqual(len(steps), 2)
        self.assertEqual([s["query"] for s in steps], ["珠海天气", "广东天气"])

        groups = assistant.get("thought_groups")
        self.assertEqual(len(groups), 1)
        # 思考原文如实保留一次，不篡改、不替模型补充它没写的第二个查询。
        self.assertEqual(groups[0]["text"], "先看看珠海未来一周的天气再决定")
        self.assertEqual(groups[0]["tool_ids"], ["t1", "t2"])

        # 两个步骤都只指向同一批次，都没有内嵌 reasoning。
        self.assertEqual([s.get("batch_id") for s in steps], [groups[0]["id"]] * 2)
        self.assertTrue(all("reasoning" not in s for s in steps))
        # 最终回答的思考与工具批次思考分开，不混淆。
        self.assertNotIn("thinking", assistant)

    def test_no_intermediate_text_still_keeps_step(self):
        entries = self._entries([
            HumanMessage(content="查天气"),
            AIMessage(
                content="",
                tool_calls=[{"name": "web_search", "args": {"query": "天气"}, "id": "t1"}],
            ),
            ToolMessage(content="工具返回正文", tool_call_id="t1", name="web_search"),
            AIMessage(content="最终回答"),
        ])
        assistant = [entry for entry in entries if entry["role"] == "assistant"][-1]
        self.assertEqual(len(assistant["steps"]), 1)
        self.assertIsNone(assistant["steps"][0].get("note"))
        self.assertEqual(assistant["steps"][0]["result"], "工具返回正文")


class CitationPromptTests(unittest.TestCase):
    def test_base_prompt_requires_bracketed_citations(self):
        prompt = build_system_prompt()
        self.assertIn("[编号]", prompt)
        self.assertIn("真实出现的编号", prompt)
        self.assertIn("不要编造编号", prompt)

    def test_domain_prompt_is_appended(self):
        prompt = build_system_prompt("领域段落")
        self.assertTrue(prompt.endswith("领域段落"))


class ExtraBodyTests(unittest.TestCase):
    def test_none_values_are_omitted(self):
        self.assertEqual(build_extra_body(enable_thinking=None), {})

    def test_multiple_extensions_are_supported(self):
        # 新增扩展参数无需改 build_extra_body 或中间件
        self.assertEqual(
            build_extra_body(enable_thinking=True, thinking_budget=1024),
            {"enable_thinking": True, "thinking_budget": 1024},
        )

    def test_request_params_map_to_current_gateway(self):
        # 供应商适配集中在 map_request_params，换网关只改这一处
        self.assertEqual(
            map_request_params(enable_thinking=True), {"enable_thinking": True}
        )
        self.assertEqual(map_request_params(enable_thinking=None), {})

    def _request(self, context: dict) -> ModelRequest:
        return ModelRequest(
            model=object(),
            messages=[],
            tools=[],
            system_message=None,
            runtime=type("R", (), {"context": context})(),
        )

    def test_middleware_injects_context_extra_body(self):
        mw = ExtraBodyMiddleware()
        request = self._request(
            {"user_id": "u", "extra_body": {"enable_thinking": False}}
        )
        settings = mw._settings(request)
        self.assertEqual(settings["extra_body"], {"enable_thinking": False})

    def test_middleware_keeps_model_default_when_no_extra_body(self):
        mw = ExtraBodyMiddleware()
        request = self._request({"user_id": "u", "extra_body": {}})
        self.assertNotIn("extra_body", mw._settings(request))

    def test_middleware_preserves_existing_model_settings(self):
        mw = ExtraBodyMiddleware()
        request = self._request({"extra_body": {"enable_thinking": True}})
        request = request.override(
            model_settings={"temperature": 0.3, "extra_body": {"top_k": 5}}
        )
        settings = mw._settings(request)
        self.assertEqual(settings["temperature"], 0.3)
        # 上下文注入的字段覆盖预设字段，其余预设字段保留
        self.assertEqual(
            settings["extra_body"], {"top_k": 5, "enable_thinking": True}
        )


if __name__ == "__main__":
    unittest.main()
