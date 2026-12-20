"""考据模式：覆盖人设 + RAG 工具 + 思考字段模型 + 上下文裁剪 + 结构化 SSE 事件。

领域 heavy 资产（RAG、思考字段、来源标注、token 统计）保留在 genshin/ 与
shared/capabilities，此处只做编排与事件翻译，不重写检索/模型兼容逻辑。
LoreMode 覆写 stream 以实现完整事件流，复用 BaseMode 的 get_agent/build_messages/invoke。
"""

from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass, replace
from typing import Any, AsyncIterator

from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, RemoveMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from domains.lore.config import (
    MAX_MODEL_CALLS_PER_TURN,
    MAX_TOOL_CALLS_PER_TURN,
    MODEL_MAX_RETRIES,
    MODEL_MAX_TOKENS,
    MODEL_TEMPERATURE,
    MODEL_TIMEOUT,
)
from domains.lore.rag.retriever import retrieve_context
from shared.common_logger import logger
from modes.base import STREAM_EVENTS, BaseMode, ModeConfig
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
    agent: str = "lore"


_LIMIT_NOTICE_PREFIXES = (
    "Model call limit", "Model call limits exceeded", "Tool call limit reached",
)
_SOURCE_RE = re.compile(r"^【\d+】来源：(.+)$", re.MULTILINE)


def _is_limit_notice(text: str) -> bool:
    return text.strip().startswith(_LIMIT_NOTICE_PREFIXES)


def _usage_from_metadata(usage: Any) -> dict[str, int] | None:
    if not isinstance(usage, dict):
        return None
    inp = int(usage.get("input_tokens") or 0)
    out = int(usage.get("output_tokens") or 0)
    total = int(usage.get("total_tokens") or (inp + out))
    details = usage.get("output_token_details")
    reasoning = int(details.get("reasoning") or 0) if isinstance(details, dict) else 0
    if inp <= 0 and out <= 0 and total <= 0:
        return None
    return {
        "input_tokens": inp, "output_tokens": out,
        "total_tokens": total, "reasoning_tokens": reasoning,
    }


def _sum_usage(calls: list[dict[str, int]]) -> dict[str, int]:
    return {
        "input_tokens": sum(c["input_tokens"] for c in calls),
        "output_tokens": sum(c["output_tokens"] for c in calls),
        "total_tokens": sum(c["total_tokens"] for c in calls),
        "reasoning_tokens": sum(c["reasoning_tokens"] for c in calls),
    }


def _normalize_source_item(item: Any) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    source = str(item.get("source") or "").strip()
    location = str(item.get("location") or "").strip()
    if not source and not location:
        return None
    result: dict[str, Any] = {"source": source or location, "location": location}
    for key in ("snippet", "url", "doc_type"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            result[key] = value.strip()
    for key in ("page", "chunk_index"):
        value = item.get(key)
        if isinstance(value, (int, float)):
            result[key] = int(value)
    return result


def _sources_from_artifact(artifact: Any) -> list[dict[str, Any]]:
    if not isinstance(artifact, dict):
        return []
    raw = artifact.get("sources")
    if not isinstance(raw, list):
        return []
    result: list[dict[str, Any]] = []
    seen: set[tuple] = set()
    for item in raw:
        normalized = _normalize_source_item(item)
        if normalized is None:
            continue
        key = (
            normalized.get("source"), normalized.get("location"),
            normalized.get("chunk_index"), normalized.get("url"),
        )
        if key in seen:
            continue
        seen.add(key)
        result.append(normalized)
    return result


def _summarize_tool_result(tool_name: str, content: str, artifact: Any = None) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("Tool call limit exceeded") or text.startswith("Execution stopped before"):
        return {"status": "error", "summary": "已达单轮工具调用上限", "sources": []}
    artifact_sources = _sources_from_artifact(artifact)
    if tool_name == "retrieve_lore":
        if text.startswith("知识库暂不可用"):
            return {"status": "error", "summary": "资料库暂不可用", "sources": []}
        if artifact_sources:
            return {"status": "done", "summary": f"命中 {len(artifact_sources)} 条资料", "sources": artifact_sources[:8]}
        if text.startswith("知识库中没有相关内容") or not text:
            return {"status": "done", "summary": "未命中相关资料", "sources": []}
        labels = [m.strip() for m in _SOURCE_RE.findall(text) if m.strip()]
        seen: set[str] = set()
        sources = []
        for label in labels:
            if label in seen:
                continue
            seen.add(label)
            source, _, location = label.partition("（")
            sources.append({"source": source.strip(), "location": location.rstrip("）").strip()})
        return {"status": "done", "summary": f"命中 {len(sources)} 条资料" if sources else "已完成检索", "sources": sources[:8]}
    if tool_name == "web_search":
        if text.startswith("搜索失败"):
            return {"status": "error", "summary": f"搜索失败：{text.split('：', 1)[-1][:120]}", "sources": []}
        match = re.search(r"结果总数\s*(\d+)", text)
        return {"status": "done", "summary": f"网络搜索返回 {match.group(1)} 条结果" if match else text[:120], "sources": artifact_sources[:5]}
    return {"status": "done", "summary": text[:120], "sources": artifact_sources}


def _tool_output_text(output: Any) -> str:
    if isinstance(output, str):
        return output
    content = getattr(output, "content", None)
    if content is not None:
        return content_to_text(content) or str(content)
    if isinstance(output, dict):
        return content_to_text(output.get("content")) or str(output.get("content") or "")
    return str(output)


LORE_DOMAIN_PROMPT = """你是一名提瓦特世界观考据助手，熟悉《原神》的历史、人物与剧情，尤其精通至冬与愚人众。
回答流程：
1. 与《原神》世界观无关的寒暄、致谢或操作类问题直接回答，不需要调用工具。
2. 凡是涉及世界观、人物、历史、剧情的问题，必须先调用 retrieve_lore 工具检索本地资料库；检索词提炼为具体实体，不要重复检索同一问题。
3. 优先依据检索结果作答，并在关键结论后标注来源，例如【来源：文件名 p.12】；引用只使用检索结果中真实出现的来源。
4. 检索结果不足时可调用 web_search 补充，但要明确区分"资料库记载"和"网络信息"。
5. 两者都找不到时，直接说明资料中没有相关记载，不要编造设定或剧情。"""


def _lore_middleware() -> list[Any]:
    """考据模式额外中间件工厂：仅限流；上下文裁剪由基类共享 ContextMiddleware 承担。"""
    result: list[Any] = []
    if MAX_TOOL_CALLS_PER_TURN > 0:
        result.append(ToolCallLimitMiddleware(tool_name=None, run_limit=MAX_TOOL_CALLS_PER_TURN, exit_behavior="continue"))
    if MAX_MODEL_CALLS_PER_TURN > 0:
        result.append(ModelCallLimitMiddleware(run_limit=MAX_MODEL_CALLS_PER_TURN, exit_behavior="end"))
    return result


def _make_lore_model_factory() -> Any:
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


LORE_CONFIG: ModeConfig = replace(
    ModeConfig(key="lore", title="提瓦特考据助手"),
    key="lore",
    title="提瓦特考据助手",
    domain_prompt=LORE_DOMAIN_PROMPT,
    tools=(retrieve_lore,),
    extra_middleware=(_lore_middleware,),
    model_factory=_make_lore_model_factory(),
    stream_kind=STREAM_EVENTS,
    enable_context=True,  # 共享近期 + 只注入当前模式摘要（基类 ContextMiddleware）
    context_schema=ChatContext,
    use_reasoning_middleware=True,
    default_error="考据失败，请稍后再试。",
)


class LoreMode(BaseMode):
    """考据模式：覆写 stream 实现完整结构化事件，复用基类 agent/消息/迭代辅助。"""

    def build_context(self, user_id: str, agent: str | None = None) -> Any:
        return ChatContext(user_id=user_id, agent="lore")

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
                messages = self.build_messages(prompt, None, agent="lore")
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
                await asyncio.to_thread(self.runtime.session_store.record_answer, user_id, request.thread_id, answer_text, None, "lore")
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

    def get_messages(self, thread_id: str) -> list[dict[str, Any]]:
        checkpoint = self.runtime.checkpointer.get({"configurable": {"thread_id": thread_id}})
        if not checkpoint:
            return []
        channel_values = checkpoint.get("channel_values") or {}
        messages = channel_values.get("messages", [])
        from shared.session_store import message_timestamp, parse_timestamp

        fallback_ts = parse_timestamp(checkpoint.get("ts"))
        result: list[dict[str, Any]] = []
        pending_steps: list[dict[str, Any]] = []
        step_map: dict[str, dict[str, Any]] = {}
        pending_thinking: list[str] = []
        pending_usage: list[dict[str, int]] = []
        from langchain_core.messages import HumanMessage

        for msg in messages:
            ts = message_timestamp(msg) or fallback_ts
            additional = getattr(msg, "additional_kwargs", {}) or {}
            msg_agent = str(additional.get("agent") or "lore")
            if isinstance(msg, HumanMessage):
                if msg.content:
                    result.append({"role": "user", "content": msg.content, "timestamp": ts, "agent": msg_agent})
                pending_steps, step_map, pending_thinking, pending_usage = [], {}, [], []
            elif isinstance(msg, AIMessage):
                usage = _usage_from_metadata(getattr(msg, "usage_metadata", None))
                if usage:
                    pending_usage.append(usage)
                reasoning = extract_reasoning(msg)
                if reasoning:
                    pending_thinking.append(reasoning)
                for tc in msg.tool_calls or []:
                    step = {"id": str(tc.get("id") or ""), "name": str(tc.get("name") or ""), "query": extract_query(tc.get("args")), "status": "done"}
                    pending_steps.append(step)
                    if step["id"]:
                        step_map[step["id"]] = step
                text = content_to_text(msg.content, join_sep="")
                if text and not _is_limit_notice(text):
                    entry: dict[str, Any] = {"role": "assistant", "content": text, "timestamp": ts, "agent": msg_agent}
                    if pending_thinking:
                        entry["thinking"] = "".join(pending_thinking)
                    if pending_steps:
                        entry["steps"] = [dict(s) for s in pending_steps]
                    if pending_usage:
                        total = _sum_usage(pending_usage)
                        total["calls"] = len(pending_usage)
                        entry["usage"] = total
                    result.append(entry)
                pending_steps, step_map, pending_thinking, pending_usage = [], {}, [], []
            elif isinstance(msg, ToolMessage):
                step = step_map.get(str(msg.tool_call_id or ""))
                if step is None:
                    continue
                info = _summarize_tool_result(str(msg.name or step["name"]), _tool_output_text(msg), artifact=getattr(msg, "artifact", None))
                step["status"] = info["status"]
                step["summary"] = info["summary"]
                if info["sources"]:
                    step["sources"] = info["sources"]
        return result


__all__ = ["LORE_CONFIG", "LoreMode", "ChatContext", "retrieve_lore"]
