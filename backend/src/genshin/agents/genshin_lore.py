"""原神世界观 Agent。

工具层用 retrieve_lore 接入 Milvus 知识库，web_search 兜底知识库外的问题；
会话状态存在独立的 genshin_chat.db，与私厨服务互不干扰。
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any

import httpx
import openai
from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    HumanMessage,
    RemoveMessage,
    ToolMessage,
)
from langchain_core.tools import tool
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from genshin.agents.chat_model import ChatDashScope
from genshin.agents.context import LoreContextMiddleware
from genshin.common.config import (
    CHAT_DB_PATH,
    DEFAULT_MODEL,
    MAX_MODEL_CALLS_PER_TURN,
    MAX_TOOL_CALLS_PER_TURN,
    MODEL_MAX_RETRIES,
    MODEL_MAX_TOKENS,
    MODEL_TEMPERATURE,
    MODEL_TIMEOUT,
    RETRIEVE_RESULT_MAX_CHARS,
    STREAM_TIMEOUT,
    WEB_SEARCH_MAX_CHARS,
)
from genshin.common.logger import logger
from genshin.common.session_store import (
    MessageTimeMiddleware,
    SessionOwnershipError,
    SessionStore,
    describe_from_history,
    message_timestamp,
    parse_timestamp,
    stamp_message_time,
)
from genshin.rag.retriever import retrieve_context


@dataclass
class ChatContext:
    """通过 astream(context=...) 传给中间件的请求上下文。"""

    user_id: str = ""


def _clip_tool_output(text: str, limit: int) -> str:
    """限制入库/上下文中的工具原文，避免单次结果过大。"""
    if limit <= 0 or len(text) <= limit:
        return text
    return text[:limit].rstrip() + f"\n…（工具结果过长已截断，原 {len(text)} 字）"


def _normalize_web_sources(results: Any, limit: int = 5) -> list[dict[str, Any]]:
    """把聚合搜索结果尽量规范化为可点击的来源列表。"""
    items: Any = results
    if isinstance(items, str):
        try:
            items = json.loads(items)
        except Exception:
            urls = re.findall(r"https?://[^\s)\]\"'，。]+", items)
            items = [{"url": url} for url in urls]
    if isinstance(items, dict):
        if isinstance(items.get("results"), list):
            items = items["results"]
        else:
            items = list(items.values())
    if not isinstance(items, list):
        return []
    sources: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        if len(sources) >= limit:
            break
        if isinstance(item, dict):
            url = str(item.get("url") or item.get("link") or item.get("href") or "").strip()
            title = str(item.get("title") or item.get("name") or url or "网页结果").strip()
            snippet = str(
                item.get("snippet")
                or item.get("summary")
                or item.get("content")
                or item.get("description")
                or ""
            ).strip()
            snippet = " ".join(snippet.split())[:160]
        elif isinstance(item, str):
            text = item.strip()
            if not text:
                continue
            match = re.search(r"https?://\S+", text)
            url = match.group(0) if match else ""
            title = text[:80]
            snippet = text[:160]
        else:
            continue
        key = url or title
        if not key or key in seen:
            continue
        seen.add(key)
        source: dict[str, Any] = {
            "source": title[:80] or url or "网页结果",
            "location": url or "网页",
        }
        if snippet:
            source["snippet"] = snippet
        if url:
            source["url"] = url
        sources.append(source)
    return sources


@tool(
    "retrieve_lore",
    description=(
        "从提瓦特/至冬资料库检索考据资料（PDF 正文、表格图、人物关系图）。"
        "回答世界观问题前必须先调用；检索词请提炼为具体人物、事件、地名等关键实体。"
    ),
    response_format="content_and_artifact",
)
async def retrieve_lore(query: str) -> tuple[str, dict[str, Any]]:
    """检索本地知识库，返回带来源的资料片段与结构化来源列表。"""
    text, sources = await asyncio.to_thread(retrieve_context, query)
    return (
        _clip_tool_output(text, RETRIEVE_RESULT_MAX_CHARS),
        {"sources": sources},
    )


@tool(
    "web_search",
    description="仅用于本地资料库未覆盖的时效性问题（如版本更新、活动与公告）；本地资料足够时不要调用。",
    response_format="content_and_artifact",
)
async def web_search(query: str) -> tuple[str, dict[str, Any]]:
    """调用聚合搜索接口。"""
    url = os.getenv("UAPIS_API_URL", "https://uapis.cn/api/v1/search/aggregate")
    headers = {}
    if api_key := os.getenv("UAPIS_API_KEY"):
        headers["Authorization"] = f"Bearer {api_key}"
    timeout = float(os.getenv("SEARCH_TIMEOUT_MS", "10000")) / 1000
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, json={"query": query}, headers=headers)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        return f"搜索失败：{exc}", {"sources": []}
    if "error" in data:
        return f"搜索失败：{data['error']}", {"sources": []}
    text = (
        f"搜索 {data.get('query', query)}："
        f"结果总数 {data.get('total_results', '')}"
        f"结果: {data.get('results', '')}"
    )
    return (
        _clip_tool_output(text, WEB_SEARCH_MAX_CHARS),
        {"sources": _normalize_web_sources(data.get("results"))},
    )


system_prompt = """
你是一名提瓦特世界观考据助手，熟悉《原神》的历史、人物与剧情，尤其精通至冬与愚人众。

回答流程：
1. 与《原神》世界观无关的寒暄、致谢或操作类问题直接回答，不需要调用工具。
2. 凡是涉及世界观、人物、历史、剧情的问题，必须先调用 retrieve_lore 工具检索本地资料库；
   检索词请提炼为具体人物、事件、地名等关键实体，不要原样重复提交同一问题；
   一次检索结果足够就直接作答，不要为同一问题反复检索。
3. 优先依据检索结果作答，并在关键结论后标注来源，例如【来源：文件名 p.12】；
   资料来自表格图或人物关系图时，标注为【来源：文件名（表格图）】或【来源：文件名（人物关系图）】。
   引用只使用检索结果中真实出现的来源。
4. 检索结果不足时可以调用 web_search 补充，但要明确区分「资料库记载」和「网络信息」。
5. 两者都找不到时，直接说明资料中没有相关记载，不要编造设定或剧情。

回答要有条理，先给结论，再给依据；不要把资料原文大段照抄，必要时总结概括。
"""

_SOURCE_RE = re.compile(r"^【\d+】来源：(.+)$", re.MULTILINE)
_LIMIT_NOTICE_PREFIXES = (
    "Model call limit",
    "Model call limits exceeded",
    "Tool call limit reached",
)


def _is_limit_notice(text: str) -> bool:
    return text.strip().startswith(_LIMIT_NOTICE_PREFIXES)


def _friendly_model_error(exc: BaseException) -> str:
    """把模型/网络异常映射为可读的中文提示，详细原因只写日志。"""
    if isinstance(
        exc,
        (
            openai.APITimeoutError,
            httpx.TimeoutException,
            TimeoutError,
            asyncio.TimeoutError,
        ),
    ):
        return "模型响应超时，请稍后重试。"
    status_code = getattr(exc, "status_code", None)
    if isinstance(exc, openai.RateLimitError) or status_code == 429:
        return "模型限流或额度不足，请稍后重试或切换模型。"
    if isinstance(
        exc, (openai.AuthenticationError, openai.PermissionDeniedError)
    ) or status_code in (401, 403):
        return "模型鉴权失败，请检查服务端模型配置。"
    message = str(exc).lower()
    if "quota" in message or "insufficient" in message or "arrearage" in message:
        return "模型限流或额度不足，请稍后重试或切换模型。"
    if isinstance(exc, openai.APIConnectionError):
        return "模型服务连接失败，请检查网络后重试。"
    return "考据失败，请稍后再试。"


def _extract_text(content: Any) -> str:
    """把字符串或 LangChain 内容块列表归一为纯文本。"""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") in ("text", "text_delta"):
                text = block.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)
    return ""


def _extract_reasoning(message: Any) -> str:
    """从消息的额外字段或内容块中取思考文本。"""
    additional = getattr(message, "additional_kwargs", None) or {}
    for key in ("reasoning_content", "reasoning"):
        value = additional.get(key)
        if isinstance(value, str) and value:
            return value
    content = getattr(message, "content", None)
    if isinstance(content, list):
        parts = []
        for block in content:
            if not isinstance(block, dict) or block.get("type") not in (
                "reasoning",
                "thinking",
            ):
                continue
            text = block.get("reasoning") or block.get("thinking") or block.get("text")
            if isinstance(text, str) and text:
                parts.append(text)
        return "".join(parts)
    return ""


def _extract_query(args: Any) -> str:
    """从工具参数里取展示用的检索词。"""
    if isinstance(args, str):
        return args.strip()
    if isinstance(args, dict):
        query = args.get("query")
        if isinstance(query, str):
            return query.strip()
        values = [
            str(value)
            for value in args.values()
            if isinstance(value, (str, int, float))
        ]
        return " ".join(values).strip()
    return ""


def _split_source(label: str) -> dict[str, str]:
    label = label.strip()
    if label.endswith("）") and "（" in label:
        index = label.rfind("（")
        return {
            "source": label[:index].strip(),
            "location": label[index + 1 : -1].strip(),
        }
    return {"source": label, "location": ""}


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
    page = item.get("page")
    if isinstance(page, (int, float)) and int(page) > 0:
        result["page"] = int(page)
    chunk_index = item.get("chunk_index")
    if isinstance(chunk_index, int):
        result["chunk_index"] = chunk_index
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
            normalized.get("source"),
            normalized.get("location"),
            normalized.get("chunk_index"),
            normalized.get("url"),
        )
        if key in seen:
            continue
        seen.add(key)
        result.append(normalized)
    return result


def _summarize_tool_result(
    tool_name: str, content: str, artifact: Any = None
) -> dict[str, Any]:
    """把工具输出压缩成前端过程面板需要的摘要与来源列表。"""
    text = content.strip()
    if text.startswith("Tool call limit exceeded") or text.startswith(
        "Execution stopped before"
    ):
        return {"status": "error", "summary": "已达单轮工具调用上限", "sources": []}
    artifact_sources = _sources_from_artifact(artifact)
    if tool_name == "retrieve_lore":
        if text.startswith("知识库暂不可用"):
            return {"status": "error", "summary": "资料库暂不可用", "sources": []}
        if artifact_sources:
            return {
                "status": "done",
                "summary": f"命中 {len(artifact_sources)} 条资料",
                "sources": artifact_sources[:8],
            }
        if text.startswith("知识库中没有相关内容") or not text:
            return {"status": "done", "summary": "未命中相关资料", "sources": []}
        labels = [match.strip() for match in _SOURCE_RE.findall(text) if match.strip()]
        seen: set[str] = set()
        sources = []
        for label in labels:
            if label in seen:
                continue
            seen.add(label)
            sources.append(_split_source(label))
        summary = f"命中 {len(sources)} 条资料" if sources else "已完成检索"
        return {"status": "done", "summary": summary, "sources": sources[:8]}
    if tool_name == "web_search":
        if text.startswith("搜索失败"):
            detail = text.split("：", 1)[-1][:120]
            return {"status": "error", "summary": f"搜索失败：{detail}", "sources": []}
        match = re.search(r"结果总数\s*(\d+)", text)
        summary = f"网络搜索返回 {match.group(1)} 条结果" if match else text[:120]
        return {
            "status": "done",
            "summary": summary,
            "sources": artifact_sources[:5],
        }
    return {"status": "done", "summary": text[:120], "sources": artifact_sources}


def _tool_output_text(output: Any) -> str:
    if isinstance(output, str):
        return output
    content = getattr(output, "content", None)
    if content is not None:
        return _extract_text(content) or str(content)
    if isinstance(output, dict):
        return _extract_text(output.get("content")) or str(output.get("content") or "")
    return str(output)


def _usage_from_metadata(usage: Any) -> dict[str, int] | None:
    """把消息的 usage_metadata 归一为 token 统计字段；无用量时返回 None。"""
    if not isinstance(usage, dict):
        return None
    input_tokens = int(usage.get("input_tokens") or 0)
    output_tokens = int(usage.get("output_tokens") or 0)
    total_tokens = int(usage.get("total_tokens") or (input_tokens + output_tokens))
    details = usage.get("output_token_details")
    reasoning_tokens = (
        int(details.get("reasoning") or 0) if isinstance(details, dict) else 0
    )
    if input_tokens <= 0 and output_tokens <= 0 and total_tokens <= 0:
        return None
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "reasoning_tokens": reasoning_tokens,
    }


def _sum_usage(calls: list[dict[str, int]]) -> dict[str, int]:
    """按回合累加多次模型调用的 token 用量。"""
    return {
        "input_tokens": sum(call["input_tokens"] for call in calls),
        "output_tokens": sum(call["output_tokens"] for call in calls),
        "total_tokens": sum(call["total_tokens"] for call in calls),
        "reasoning_tokens": sum(call["reasoning_tokens"] for call in calls),
    }


connection = sqlite3.connect(str(CHAT_DB_PATH), check_same_thread=False)
connection.execute("PRAGMA journal_mode=WAL")
connection.execute("PRAGMA busy_timeout=5000")


class _AsyncThreadSqliteSaver(SqliteSaver):
    """在 SqliteSaver 基础上补齐异步接口：委托给同步实现并放到线程池执行。

    LangGraph 的 astream/aget_state 需要异步 checkpointer，这里保留同步读取与
    删除能力供历史回放使用。
    """

    async def aget_tuple(self, config):
        return await asyncio.to_thread(self.get_tuple, config)

    async def aput(self, config, checkpoint, metadata, new_versions):
        return await asyncio.to_thread(
            self.put, config, checkpoint, metadata, new_versions
        )

    async def aput_writes(self, config, writes, task_id, task_path=""):
        await asyncio.to_thread(self.put_writes, config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id):
        await asyncio.to_thread(self.delete_thread, thread_id)

    async def alist(self, config, *, filter=None, before=None, limit=None):
        items = await asyncio.to_thread(
            lambda: list(self.list(config, filter=filter, before=before, limit=limit))
        )
        for item in items:
            yield item


checkpointer = _AsyncThreadSqliteSaver(connection)
checkpointer.setup()
session_store = SessionStore(CHAT_DB_PATH)  # 会话摘要统一存数据库，不依赖浏览器端口/地址

_agents: dict[str, object] = {}
_agents_lock = threading.Lock()


def _build_agent(chat_model: Any, *, saver: Any = None, store: SessionStore | None = None):
    active_store = store or session_store
    middleware: list[Any] = [
        MessageTimeMiddleware(),
        LoreContextMiddleware(active_store),
    ]
    if MAX_TOOL_CALLS_PER_TURN > 0:
        middleware.append(
            ToolCallLimitMiddleware(
                tool_name=None,
                run_limit=MAX_TOOL_CALLS_PER_TURN,
                exit_behavior="continue",
            )
        )
    if MAX_MODEL_CALLS_PER_TURN > 0:
        middleware.append(
            ModelCallLimitMiddleware(
                run_limit=MAX_MODEL_CALLS_PER_TURN,
                exit_behavior="end",
            )
        )
    return create_agent(
        chat_model,
        tools=[retrieve_lore, web_search],
        system_prompt=system_prompt,
        middleware=middleware,
        checkpointer=checkpointer if saver is None else saver,
        context_schema=ChatContext,
    )


def get_agent(model: str | None = None):
    """按模型名缓存 agent，避免每个请求重复创建；checkpointer 共用同一份会话存储。"""
    name = (model or "").strip() or DEFAULT_MODEL
    if not name:
        raise RuntimeError("未配置默认模型（GENSHIN_DEFAULT_MODEL 或 QWEN4_MAX_MODEL）")
    cached = _agents.get(name)
    if cached is not None:
        return cached
    with _agents_lock:
        cached = _agents.get(name)
        if cached is not None:
            return cached
        model_kwargs: dict[str, Any] = {
            "model": name,
            "base_url": os.getenv("DASHSCOPE_BASE_URL"),
            "api_key": os.getenv("DASHSCOPE_API_KEY"),
            "stream_usage": True,
            "timeout": MODEL_TIMEOUT,
            "max_retries": MODEL_MAX_RETRIES,
        }
        if MODEL_TEMPERATURE is not None:
            model_kwargs["temperature"] = MODEL_TEMPERATURE
        if MODEL_MAX_TOKENS is not None:
            model_kwargs["max_tokens"] = MODEL_MAX_TOKENS
        chat_model = ChatDashScope(**model_kwargs)
        agent = _build_agent(chat_model)
        _agents[name] = agent
        return agent


def _last_human_index(messages: list[Any]) -> int | None:
    for index in range(len(messages) - 1, -1, -1):
        if isinstance(messages[index], HumanMessage):
            return index
    return None


async def reset_tail_for_regenerate(
    thread_id: str, model: str | None = None
) -> None:
    """删除 checkpoint 中最后一条用户提问之后的全部消息，保留用户提问本身。"""
    agent = get_agent(model)
    config = {"configurable": {"thread_id": thread_id}}
    state = await agent.aget_state(config)
    messages = list((state.values or {}).get("messages") or []) if state else []
    last_human = _last_human_index(messages)
    if last_human is None:
        raise ValueError("没有可重新生成的问题")
    tail = messages[last_human + 1 :]
    if not tail:
        return
    await agent.aupdate_state(
        config,
        {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *messages[: last_human + 1]]},
    )


def _cleanup_after_cancel(agent: Any, config: dict[str, Any]) -> None:
    """取消生成后清理不完整的尾部消息，保留用户提问，避免悬空工具调用。"""
    try:
        state = agent.get_state(config)
        messages = list((state.values or {}).get("messages") or []) if state else []
        last_human = _last_human_index(messages)
        if last_human is None:
            return
        tail = messages[last_human + 1 :]
        if not tail:
            return
        last = tail[-1]
        if (
            isinstance(last, AIMessage)
            and not last.tool_calls
            and _extract_text(last.content).strip()
        ):
            return
        agent.update_state(
            config,
            {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *messages[: last_human + 1]]},
        )
        logger.info(
            "已清理取消生成留下的不完整尾部消息: thread_id=%s tail=%s",
            config.get("configurable", {}).get("thread_id"),
            len(tail),
        )
    except Exception:
        logger.exception("清理取消生成状态失败")


async def stream_events(
    user_id: str,
    prompt: str | None,
    thread_id: str,
    model: str | None = None,
    *,
    regenerate: bool = False,
):
    """结构化流式回答，yield (事件名, 数据字典)。

    事件：thinking（思考增量）、text（正文增量）、tool_start / tool_end（工具流程）、
    usage（本次回答累计 token 用量）、done（完成）、error（失败）。
    旧版纯文本接口由 stream_answer 过滤正文事件得到。
    """
    logger.info(
        "[用户]: %s, thread_id: %s, model: %s, regenerate: %s",
        prompt,
        thread_id,
        model,
        regenerate,
    )
    started_at = time.perf_counter()
    agent = None
    config = {"configurable": {"thread_id": thread_id}}
    answer_parts: list[str] = []
    pending_tools: dict[str, dict[str, Any]] = {}
    usage_by_call: dict[str, dict[str, int]] = {}
    call_started: dict[str, float] = {}
    call_durations_ms: dict[str, int] = {}
    tool_call_count = 0
    current_call_seq = 0
    first_token_at: float | None = None
    try:
        agent = get_agent(model)
        message = None
        if not regenerate:
            if prompt is None:
                raise ValueError("缺少用户消息")
            message = stamp_message_time(
                HumanMessage(content=prompt, id=str(uuid.uuid4()))
            )
        input_state = {"messages": [message]} if message is not None else {"messages": []}
        iterator = agent.astream(
            input_state,
            config,
            context=ChatContext(user_id=user_id),
            stream_mode=["messages", "tools"],
        ).__aiter__()
        deadline = time.monotonic() + STREAM_TIMEOUT
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("stream timeout")
            try:
                async with asyncio.timeout(remaining):
                    mode, data = await iterator.__anext__()
            except StopAsyncIteration:
                break
            if mode == "messages":
                chunk, metadata = data
                # 流式模型产出 AIMessageChunk；非流式回退时可能是完整 AIMessage
                if not isinstance(chunk, (AIMessageChunk, AIMessage)):
                    continue
                node = (metadata or {}).get("langgraph_node")
                if node and node != "model":
                    continue
                call_key = str(getattr(chunk, "id", "") or f"call_{current_call_seq}")
                call_started.setdefault(call_key, time.perf_counter())
                if first_token_at is None:
                    first_token_at = time.perf_counter()
                usage = _usage_from_metadata(getattr(chunk, "usage_metadata", None))
                if usage:
                    usage_by_call[call_key] = usage
                    call_durations_ms[call_key] = int(
                        (time.perf_counter() - call_started[call_key]) * 1000
                    )
                    total = _sum_usage(list(usage_by_call.values()))
                    total["calls"] = len(usage_by_call)
                    yield ("usage", total)
                reasoning = _extract_reasoning(chunk)
                if reasoning:
                    yield ("thinking", {"delta": reasoning})
                text = _extract_text(chunk.content)
                if text:
                    answer_parts.append(text)
                    yield ("text", {"delta": text})
            elif mode == "tools":
                event_name = data.get("event")
                if event_name == "tool-started":
                    current_call_seq += 1
                    tool_call_count += 1
                    call_id = str(data.get("tool_call_id") or "")
                    tool_name = str(data.get("tool_name") or "")
                    pending_tools[call_id] = {
                        "name": tool_name,
                        "started": time.perf_counter(),
                    }
                    yield (
                        "tool_start",
                        {
                            "id": call_id,
                            "name": tool_name,
                            "query": _extract_query(data.get("input")),
                        },
                    )
                elif event_name in ("tool-finished", "tool-error"):
                    call_id = str(data.get("tool_call_id") or "")
                    pending = pending_tools.pop(call_id, {})
                    output = data.get("output")
                    tool_name = str(
                        getattr(output, "name", None) or pending.get("name") or ""
                    )
                    started = pending.get("started")
                    duration_ms = (
                        int((time.perf_counter() - started) * 1000) if started else 0
                    )
                    if event_name == "tool-error":
                        result = {
                            "status": "error",
                            "summary": f"工具执行失败：{str(data.get('message') or '')[:120]}",
                            "sources": [],
                        }
                    else:
                        result = _summarize_tool_result(
                            tool_name,
                            _tool_output_text(output),
                            artifact=getattr(output, "artifact", None),
                        )
                        if (
                            getattr(output, "status", None) == "error"
                            and result["status"] != "error"
                        ):
                            result["status"] = "error"
                    yield (
                        "tool_end",
                        {
                            "id": call_id,
                            "name": tool_name,
                            "status": result["status"],
                            "duration_ms": duration_ms,
                            "summary": result["summary"],
                            "sources": result["sources"],
                        },
                    )

        # 模型调用达到硬上限时 LangGraph 注入一条英文结束消息，需要补发中文提示。
        try:
            state = await agent.aget_state(config)
            messages = list((state.values or {}).get("messages") or []) if state else []
            if messages and isinstance(messages[-1], AIMessage):
                last_text = _extract_text(messages[-1].content).strip()
                if _is_limit_notice(last_text):
                    notice = (
                        "（已达到本轮模型调用上限，以上为现有资料能确认的内容；"
                        "如需继续，请再发一条消息。）"
                    )
                    answer_parts.append(notice)
                    yield ("text", {"delta": notice})
        except Exception:
            logger.exception("检查模型调用上限结束状态失败")

        answer_text = "".join(answer_parts).strip()
        if answer_text:
            await asyncio.to_thread(
                session_store.record_answer, user_id, thread_id, answer_text
            )
        usage_total = _sum_usage(list(usage_by_call.values())) if usage_by_call else {}
        logger.info(
            "回答完成: model=%s thread_id=%s 模型调用=%s 工具调用=%s "
            "首token=%.2fs 各次耗时ms=%s 总耗时=%.2fs tokens=%s",
            model or DEFAULT_MODEL,
            thread_id,
            len(usage_by_call),
            tool_call_count,
            (first_token_at - started_at) if first_token_at is not None else 0.0,
            call_durations_ms,
            time.perf_counter() - started_at,
            usage_total,
        )
        yield ("done", {"thread_id": thread_id})
    except asyncio.CancelledError:
        logger.info(
            "用户停止生成: thread_id=%s 已输出=%s 字",
            thread_id,
            len("".join(answer_parts)),
        )
        if agent is not None:
            _cleanup_after_cancel(agent, config)
        raise
    except GeneratorExit:
        if agent is not None:
            _cleanup_after_cancel(agent, config)
        raise
    except TimeoutError as exc:
        logger.error("原神 Agent 回答超时: %s", exc)
        yield ("error", {"message": "模型响应超时，请稍后重试。"})
    except Exception as exc:
        logger.error("原神 Agent 回答失败: %s", exc, exc_info=True)
        yield ("error", {"message": _friendly_model_error(exc)})


async def stream_answer(
    user_id: str,
    prompt: str | None,
    thread_id: str,
    model: str | None = None,
    *,
    regenerate: bool = False,
):
    """旧版纯文本流：仅转发正文，保留给旧客户端兼容。"""
    async for event, data in stream_events(
        user_id, prompt, thread_id, model, regenerate=regenerate
    ):
        if event == "text":
            yield data["delta"]
        elif event == "error":
            yield data["message"]


def get_messages(thread_id: str) -> list[dict[str, Any]]:
    """读取会话历史；助手消息附带思考文本、工具步骤与 token 用量，供前端还原。"""
    checkpoint = checkpointer.get({"configurable": {"thread_id": thread_id}})
    if not checkpoint:
        return []
    channel_values = checkpoint.get("channel_values") or {}
    messages = channel_values.get("messages", [])
    fallback_ts = parse_timestamp(checkpoint.get("ts"))
    result: list[dict[str, Any]] = []
    pending_steps: list[dict[str, Any]] = []
    step_map: dict[str, dict[str, Any]] = {}
    pending_thinking: list[str] = []
    pending_usage: list[dict[str, int]] = []
    for msg in messages:
        timestamp = message_timestamp(msg)
        if timestamp is None:
            timestamp = fallback_ts
        if isinstance(msg, HumanMessage):
            if msg.content:
                result.append({"role": "user", "content": msg.content, "timestamp": timestamp})
            pending_steps = []
            step_map = {}
            pending_thinking = []
            pending_usage = []
        elif isinstance(msg, AIMessage):
            usage = _usage_from_metadata(getattr(msg, "usage_metadata", None))
            if usage:
                pending_usage.append(usage)
            reasoning = _extract_reasoning(msg)
            if reasoning:
                pending_thinking.append(reasoning)
            for tool_call in msg.tool_calls or []:
                step = {
                    "id": str(tool_call.get("id") or ""),
                    "name": str(tool_call.get("name") or ""),
                    "query": _extract_query(tool_call.get("args")),
                    "status": "done",
                }
                pending_steps.append(step)
                if step["id"]:
                    step_map[step["id"]] = step
            text = _extract_text(msg.content)
            if text and not _is_limit_notice(text):
                entry: dict[str, Any] = {
                    "role": "assistant",
                    "content": text,
                    "timestamp": timestamp,
                }
                if pending_thinking:
                    entry["thinking"] = "".join(pending_thinking)
                if pending_steps:
                    entry["steps"] = [dict(step) for step in pending_steps]
                if pending_usage:
                    total = _sum_usage(pending_usage)
                    total["calls"] = len(pending_usage)
                    entry["usage"] = total
                result.append(entry)
                pending_steps = []
                step_map = {}
                pending_thinking = []
                pending_usage = []
        elif isinstance(msg, ToolMessage):
            step = step_map.get(str(msg.tool_call_id or ""))
            if step is None:
                continue
            tool_name = str(msg.name or step["name"])
            info = _summarize_tool_result(
                tool_name,
                _tool_output_text(msg),
                artifact=getattr(msg, "artifact", None),
            )
            step["status"] = info["status"]
            step["summary"] = info["summary"]
            if info["sources"]:
                step["sources"] = info["sources"]
    return result


def clear_messages(thread_id: str) -> None:
    checkpointer.delete_thread(thread_id)


def describe_session(thread_id: str) -> dict[str, Any] | None:
    """为旧 checkpoint 生成会话摘要，用于首次列表查询时回填。"""
    history = get_messages(thread_id)
    if not history:
        return None
    checkpoint = checkpointer.get({"configurable": {"thread_id": thread_id}})
    timestamp = checkpoint.get("ts") if isinstance(checkpoint, dict) else None
    return describe_from_history(history, timestamp)
