"""基础流式翻译测试：思考/正文/工具/来源/用量对所有模式通用。"""

from __future__ import annotations

import unittest

from langchain_core.messages import AIMessageChunk

from modes.base import BaseMode, ModeConfig, StreamState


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
            content = "结果总数 2 条"
            artifact = {"sources": [
                {"source": "新闻", "url": "https://example.com/a"},
                {"source": "天气", "url": "https://example.com/b"},
            ]}

        end = self.mode.translate_chunk(
            "tools", {"event": "tool-finished", "tool_call_id": "t1", "output": _Output()}, state
        )
        self.assertEqual(end[0][0], "tool_end")
        payload = end[0][1]
        self.assertEqual(payload["status"], "done")
        self.assertEqual(len(payload["sources"]), 2)
        self.assertIn("返回 2 条结果", payload["summary"])

    def test_no_reasoning_emits_no_thinking_event(self):
        state = StreamState()
        events = self.mode.translate_chunk(
            "messages", (_ai_chunk("正文", msg_id="c1"), {}), state
        )
        self.assertNotIn("thinking", [name for name, _ in events])


if __name__ == "__main__":
    unittest.main()
