"""考据模式：覆盖人设 + RAG 工具 + 思考字段模型 + 上下文裁剪 + 结构化 SSE 事件。

领域 heavy 资产（RAG、思考字段、来源标注、token 统计）保留在 genshin/ 与
shared/capabilities，此处只做编排与事件翻译，不重写检索/模型兼容逻辑。
GenshinMode 覆写 stream 以实现完整事件流，复用 BaseMode 的 get_agent/build_messages/invoke。
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, replace
from typing import Any, AsyncIterator

from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, RemoveMessage
from langchain_core.tools import tool
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from domains.genshin.config import (
    MAX_MODEL_CALLS_PER_TURN,
    MAX_TOOL_CALLS_PER_TURN,
    MODEL_MAX_RETRIES,
    MODEL_MAX_TOKENS,
    MODEL_TEMPERATURE,
    MODEL_TIMEOUT,
)
from domains.genshin.rag.retriever import retrieve_context
from shared.common_logger import logger
from modes.base import (
    STREAM_EVENTS,
    BaseMode,
    ModeConfig,
    _sum_usage,
    _summarize_tool_result,
    _tool_output_text,
    _usage_from_metadata,
)
from shared.capabilities.models import reasoning_model_factory
from shared.capabilities.tools import _clip_tool_output, normalize_web_sources
from shared.schemas import ChatRequest
from shared.text import content_to_text, extract_query, extract_reasoning

# ---- 考据专用 RAG 工具（领域新增，不进基础层） ----
@tool(
    "retrieve_lore",
    description=(
        "从提瓦特/至冬资料库检索考据资料（PDF 正文、表格图、人物关系图）。"
        "回答世界观问题前必须先调用；检索词请提炼为具体人物、事件、地名等关键实体。"
    ),
    response_format="content_and_artifact",
)
async def retrieve_lore(query: str) -> tuple[str, dict[str, Any]]:
    text, sources = await asyncio.to_thread(retrieve_context, query)
    return (_clip_tool_output(text, 5000), {"sources": sources})


@dataclass
class ChatContext:
    user_id: str = ""
    agent: str = "genshin"


GENSHIN_DOMAIN_PROMPT = """你是一名提瓦特世界观考据助手，熟悉《原神》的历史、人物与剧情，尤其精通至冬与愚人众。
回答流程：
1. 与《原神》世界观无关的寒暄、致谢或操作类问题直接回答，不需要调用工具。
2. 凡是涉及世界观、人物、历史、剧情的问题，必须先调用 retrieve_lore 工具检索本地资料库；检索词提炼为具体实体，不要重复检索同一问题。
3. 优先依据检索结果作答，并在关键结论后标注来源，例如【来源：文件名 p.12】；引用只使用检索结果中真实出现的来源。
4. 检索结果不足时可调用 web_search 补充，但要明确区分"资料库记载"和"网络信息"。
5. 两者都找不到时，直接说明资料中没有相关记载，不要编造设定或剧情。"""


def _genshin_middleware() -> list[Any]:
    """考据模式额外中间件工厂：仅限流；上下文裁剪由基类共享 ContextMiddleware 承担。"""
    result: list[Any] = []
    if MAX_TOOL_CALLS_PER_TURN > 0:
        result.append(ToolCallLimitMiddleware(tool_name=None, run_limit=MAX_TOOL_CALLS_PER_TURN, exit_behavior="continue"))
    if MAX_MODEL_CALLS_PER_TURN > 0:
        result.append(ModelCallLimitMiddleware(run_limit=MAX_MODEL_CALLS_PER_TURN, exit_behavior="end"))
    return result


def _make_genshin_model_factory() -> Any:
    kwargs: dict[str, Any] = {
        "stream_usage": True,
        "timeout": MODEL_TIMEOUT,
        "max_retries": MODEL_MAX_RETRIES,
    }
    if MODEL_TEMPERATURE is not None:
        kwargs["temperature"] = MODEL_TEMPERATURE
    if MODEL_MAX_TOKENS is not None:
        kwargs["max_tokens"] = MODEL_MAX_TOKENS
    return reasoning_model_factory(**kwargs)


GENSHIN_CONFIG: ModeConfig = replace(
    ModeConfig(key="genshin", title="提瓦特考据助手"),
    key="genshin",
    title="提瓦特考据助手",
    domain_prompt=GENSHIN_DOMAIN_PROMPT,
    tools=(retrieve_lore,),
    extra_middleware=(_genshin_middleware,),
    model_factory=_make_genshin_model_factory(),
    stream_kind=STREAM_EVENTS,
    enable_context=True,  # 共享近期 + 只注入当前模式摘要（基类 ContextMiddleware）
    context_schema=ChatContext,
    use_reasoning_middleware=True,
    default_error="考据失败，请稍后再试。",
)


class GenshinMode(BaseMode):
    """考据模式：覆写 stream 实现完整结构化事件，复用基类 agent/消息/迭代辅助。"""

    def build_context(self, user_id: str, agent: str | None = None) -> Any:
        return ChatContext(user_id=user_id, agent="genshin")

    async def stream(self, request: ChatRequest, user_id: str) -> AsyncIterator[tuple[str, Any]]:
        started_at = time.perf_counter()
        agent = None
        answer_parts: list[str] = []
        pending_tools: dict[str, dict[str, Any]] = {}
        usage_by_call: dict[str, dict[str, int]] = {}
        call_started: dict[str, float] = {}
        call_seq = 0
        tool_count = 0
        try:
            agent = await self.get_agent(request.model)
            thread_config = self.build_config(request.thread_id, user_id)
            if request.regenerate:
                await self._reset_tail(agent, thread_config)
                messages: list[Any] = []
            else:
                prompt = (request.message or "").strip()
                if not prompt:
                    yield ("error", {"message": "消息不能为空"})
                    return
                messages = self.build_messages(prompt, None, agent="genshin")
            async for mode, data in self.invoke(agent, messages, thread_config, self.build_context(user_id)):
                if mode == "messages":
                    chunk, _meta = data
                    if not isinstance(chunk, (AIMessageChunk, AIMessage)):
                        continue
                    call_key = str(getattr(chunk, "id", "") or f"call_{call_seq}")
                    call_started.setdefault(call_key, time.perf_counter())
                    usage = _usage_from_metadata(getattr(chunk, "usage_metadata", None))
                    if usage:
                        usage_by_call[call_key] = usage
                        total = _sum_usage(list(usage_by_call.values()))
                        total["calls"] = len(usage_by_call)
                        yield ("usage", total)
                    reasoning = extract_reasoning(chunk)
                    if reasoning:
                        yield ("thinking", {"delta": reasoning})
                    text = content_to_text(chunk.content, join_sep="")
                    if text:
                        answer_parts.append(text)
                        yield ("text", {"delta": text})
                elif mode == "tools":
                    event_name = data.get("event")
                    if event_name == "tool-started":
                        call_seq += 1
                        tool_count += 1
                        call_id = str(data.get("tool_call_id") or "")
                        tool_name = str(data.get("tool_name") or "")
                        pending_tools[call_id] = {"name": tool_name, "started": time.perf_counter()}
                        yield ("tool_start", {"id": call_id, "name": tool_name, "query": extract_query(data.get("input"))})
                    elif event_name in ("tool-finished", "tool-error"):
                        call_id = str(data.get("tool_call_id") or "")
                        pending = pending_tools.pop(call_id, {})
                        output = data.get("output")
                        tool_name = str(getattr(output, "name", None) or pending.get("name") or "")
                        started = pending.get("started")
                        duration_ms = int((time.perf_counter() - started) * 1000) if started else 0
                        if event_name == "tool-error":
                            result = {"status": "error", "summary": f"工具执行失败：{str(data.get('message') or '')[:120]}", "sources": []}
                        else:
                            result = _summarize_tool_result(tool_name, _tool_output_text(output), artifact=getattr(output, "artifact", None))
                        yield ("tool_end", {"id": call_id, "name": tool_name, "status": result["status"], "duration_ms": duration_ms, "summary": result["summary"], "sources": result["sources"]})
            answer_text = "".join(answer_parts).strip()
            if answer_text:
                await asyncio.to_thread(self.runtime.session_store.record_answer, user_id, request.thread_id, answer_text, None, "genshin")
            logger.info("考据回答完成: thread=%s 工具=%s 耗时=%.2fs", request.thread_id, tool_count, time.perf_counter() - started_at)
            yield ("done", {"thread_id": request.thread_id})
        except asyncio.CancelledError:
            if agent is not None:
                self._cleanup_after_cancel(agent, self.build_config(request.thread_id, user_id))
            raise
        except TimeoutError:
            yield ("error", {"message": "模型响应超时，请稍后重试。"})
        except Exception as exc:
            logger.exception("考据回答失败")
            yield ("error", {"message": self.friendly_error(exc)})

    async def _reset_tail(self, agent: Any, config: dict[str, Any]) -> None:
        state = await agent.aget_state(config)
        messages = list((state.values or {}).get("messages") or []) if state else []
        last_human = None
        for i in range(len(messages) - 1, -1, -1):
            if isinstance(messages[i], HumanMessage):
                last_human = i
                break
        if last_human is None:
            return
        await agent.aupdate_state(config, {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *messages[: last_human + 1]]})

    def _cleanup_after_cancel(self, agent: Any, config: dict[str, Any]) -> None:
        try:
            state = agent.get_state(config)
            messages = list((state.values or {}).get("messages") or []) if state else []
            last_human = None
            for i in range(len(messages) - 1, -1, -1):
                if isinstance(messages[i], HumanMessage):
                    last_human = i
                    break
            if last_human is None:
                return
            tail = messages[last_human + 1:]
            if not tail:
                return
            last = tail[-1]
            if isinstance(last, AIMessage) and not last.tool_calls and content_to_text(last.content).strip():
                return
            agent.update_state(config, {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *messages[: last_human + 1]]})
        except Exception:
            logger.exception("清理取消状态失败")


__all__ = ["GENSHIN_CONFIG", "GenshinMode", "ChatContext", "retrieve_lore"]
