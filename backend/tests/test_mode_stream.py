"""基础流式翻译测试：思考/正文/工具/来源/用量对所有模式通用。"""

from __future__ import annotations

import unittest

from langchain.agents.middleware import ModelRequest
from langchain_core.messages import AIMessageChunk

from modes.base import BaseMode, ModeConfig, StreamState
from shared.capabilities.middleware import ExtraBodyMiddleware
from shared.capabilities.models import build_extra_body, map_request_params
from shared.capabilities.prompts import build_system_prompt


class _RuntimeStub:
    """translate_chunk 不需要真实 runtime。"""


def _ai_chunk(text: str = "", reasoning: str = "", usage: dict | None = None, msg_id: str = "") -> AIMessageChunk:
    chunk = AIMessageChunk(content=text, id=msg_id)
    if reasoning:
        chunk.additional_kwargs["reasoning_content"] = reasoning
    if usage:
        chunk.usage_metadata = usage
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
            "messages", (_ai_chunk("你好", reasoning="让我想想", msg_id="c1"), {}), state
        )
        kinds = [name for name, _ in events]
        self.assertIn("thinking", kinds)
        self.assertIn("text", kinds)
        payload = dict(events)["thinking"]
        self.assertEqual(payload["delta"], "让我想想")
        self.assertEqual("".join(state.answer_parts), "你好")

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

    def test_no_reasoning_emits_no_thinking_event(self):
        state = StreamState()
        events = self.mode.translate_chunk(
            "messages", (_ai_chunk("正文", msg_id="c1"), {}), state
        )
        self.assertNotIn("thinking", [name for name, _ in events])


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
