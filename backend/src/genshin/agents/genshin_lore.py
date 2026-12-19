"""原神世界观 Agent。

工具层用 retrieve_lore 接入 Milvus 知识库，web_search 兜底知识库外的问题；
会话状态存在独立的 genshin_chat.db，与私厨服务互不干扰。
"""

import os
import re
import sqlite3
import time
import uuid
from typing import Any

import httpx
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.sqlite import SqliteSaver

from genshin.agents.chat_model import ChatDashScope
from genshin.agents.context import LoreContextMiddleware
from genshin.common.config import (
    CHAT_DB_PATH,
    DEFAULT_MODEL,
    RETRIEVE_RESULT_MAX_CHARS,
    WEB_SEARCH_MAX_CHARS,
)
from genshin.common.logger import logger
from genshin.common.session_store import (
    MessageTimeMiddleware,
    SessionStore,
    describe_from_history,
    message_timestamp,
    parse_timestamp,
    stamp_message_time,
)
from genshin.rag.retriever import retrieve


def _clip_tool_output(text: str, limit: int) -> str:
    """限制入库/上下文中的工具原文，避免单次结果过大。"""
    if limit <= 0 or len(text) <= limit:
        return text
    return text[:limit].rstrip() + f"\n…（工具结果过长已截断，原 {len(text)} 字）"


@tool(
    "retrieve_lore",
    description="从提瓦特/至冬资料库检索考据资料（PDF 正文、表格图、人物关系图）。回答世界观问题前必须先调用。",
)
def retrieve_lore(query: str) -> str:
    """检索本地知识库，返回带来源的资料片段。"""
    return _clip_tool_output(retrieve(query), RETRIEVE_RESULT_MAX_CHARS)


@tool("web_search", description="搜索任何东西，用于知识库没有覆盖的时效性问题。")
def web_search(query: str) -> str:
    """调用聚合搜索接口。"""
    url = os.getenv("UAPIS_API_URL", "https://uapis.cn/api/v1/search/aggregate")
    headers = {}
    if api_key := os.getenv("UAPIS_API_KEY"):
        headers["Authorization"] = f"Bearer {api_key}"
    timeout = float(os.getenv("SEARCH_TIMEOUT_MS", "10000")) / 1000
    try:
        resp = httpx.post(url, json={"query": query}, headers=headers, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        return f"搜索失败：{exc}"
    if "error" in data:
        return f"搜索失败：{data['error']}"
    text = (
        f"搜索 {data.get('query', query)}："
        f"结果总数 {data.get('total_results', '')}"
        f"结果: {data.get('results', '')}"
    )
    return _clip_tool_output(text, WEB_SEARCH_MAX_CHARS)


system_prompt = """
你是一名提瓦特世界观考据助手，熟悉《原神》的历史、人物与剧情，尤其精通至冬与愚人众。

回答流程：
1. 凡是涉及世界观、人物、历史、剧情的问题，必须先调用 retrieve_lore 工具检索本地资料库。
2. 优先依据检索结果作答，并在关键结论后标注来源，例如【来源：文件名 p.12】；
   资料来自表格图或人物关系图时，标注为【来源：文件名（表格图）】或【来源：文件名（人物关系图）】。
3. 检索结果不足时，可以调用 web_search 补充，但要明确区分「资料库记载」和「网络信息」。
4. 两者都找不到时，直接说明资料中没有相关记载，不要编造设定或剧情。

回答要有条理，先给结论，再给依据；不要把资料原文大段照抄，必要时总结概括。
"""

_SOURCE_RE = re.compile(r"^【\d+】来源：(.+)$", re.MULTILINE)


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


def _summarize_tool_result(tool_name: str, content: str) -> dict[str, Any]:
    """把工具输出压缩成前端过程面板需要的摘要与来源列表。"""
    text = content.strip()
    if tool_name == "retrieve_lore":
        if text.startswith("知识库暂不可用"):
            return {"status": "error", "summary": "资料库暂不可用", "sources": []}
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
        return {"status": "done", "summary": summary, "sources": []}
    return {"status": "done", "summary": text[:120], "sources": []}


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
checkpointer = SqliteSaver(connection)
checkpointer.setup()
session_store = SessionStore(CHAT_DB_PATH)  # 会话摘要统一存数据库，不依赖浏览器端口/地址

_agents: dict[str, object] = {}


def get_agent(model: str | None = None):
    """按模型名缓存 agent，避免每个请求重复创建；checkpointer 共用同一份会话存储。"""
    name = (model or "").strip() or DEFAULT_MODEL
    if not name:
        raise RuntimeError("未配置默认模型（GENSHIN_DEFAULT_MODEL 或 QWEN4_MAX_MODEL）")
    if name not in _agents:
        chat_model = ChatDashScope(
            model=name,
            base_url=os.getenv("DASHSCOPE_BASE_URL"),
            api_key=os.getenv("DASHSCOPE_API_KEY"),
            stream_usage=True,
        )
        _agents[name] = create_agent(
            chat_model,
            tools=[retrieve_lore, web_search],
            system_prompt=system_prompt,
            middleware=[LoreContextMiddleware(), MessageTimeMiddleware()],
            checkpointer=checkpointer,
        )
    return _agents[name]


def stream_events(
    prompt: str, img_url: str | None, thread_id: str, model: str | None = None
):
    """结构化流式回答，yield (事件名, 数据字典)。

    事件：thinking（思考增量）、text（正文增量）、tool_start / tool_end（工具流程）、
    usage（本次回答累计 token 用量）、done（完成）、error（失败）。
    旧版纯文本接口由 stream_answer 过滤正文事件得到。
    """
    logger.info("[用户]: %s, image: %s, thread_id: %s, model: %s", prompt, img_url, thread_id, model)
    try:
        agent = get_agent(model)
        user_message_id = str(uuid.uuid4())
        if not img_url or not img_url.strip():
            message = stamp_message_time(
                HumanMessage(content=prompt, id=user_message_id)
            )
        else:
            message = stamp_message_time(
                HumanMessage(
                    content=[
                        {"type": "image", "url": img_url},
                        {"type": "text", "text": prompt},
                    ],
                    id=user_message_id,
                )
            )
        pending_tools: dict[str, dict[str, Any]] = {}
        usage_by_call: dict[str, dict[str, int]] = {}
        for mode, data in agent.stream(
            {"messages": [message]},
            {"configurable": {"thread_id": thread_id}},
            stream_mode=["messages", "tools"],
        ):
            if mode == "messages":
                chunk, metadata = data
                if not isinstance(chunk, AIMessageChunk):
                    continue
                node = (metadata or {}).get("langgraph_node")
                if node and node != "model":
                    continue
                usage = _usage_from_metadata(getattr(chunk, "usage_metadata", None))
                if usage:
                    call_id = str(
                        getattr(chunk, "id", "") or f"call_{len(usage_by_call) + 1}"
                    )
                    usage_by_call[call_id] = usage
                    total = _sum_usage(list(usage_by_call.values()))
                    total["calls"] = len(usage_by_call)
                    yield ("usage", total)
                reasoning = _extract_reasoning(chunk)
                if reasoning:
                    yield ("thinking", {"delta": reasoning})
                text = _extract_text(chunk.content)
                if text:
                    yield ("text", {"delta": text})
            elif mode == "tools":
                event_name = data.get("event")
                if event_name == "tool-started":
                    call_id = str(data.get("tool_call_id") or "")
                    tool_name = str(data.get("tool_name") or "")
                    pending_tools[call_id] = {
                        "name": tool_name,
                        "started": time.perf_counter(),
                    }
                    yield ("tool_start", {
                        "id": call_id,
                        "name": tool_name,
                        "query": _extract_query(data.get("input")),
                    })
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
                            tool_name, _tool_output_text(output)
                        )
                        if getattr(output, "status", None) == "error" and result["status"] != "error":
                            result["status"] = "error"
                    yield ("tool_end", {
                        "id": call_id,
                        "name": tool_name,
                        "status": result["status"],
                        "duration_ms": duration_ms,
                        "summary": result["summary"],
                        "sources": result["sources"],
                    })
        yield ("done", {"thread_id": thread_id})
    except Exception as exc:
        logger.error("原神 Agent 回答失败: %s", exc)
        yield ("error", {"message": "考据失败，请稍后再试。"})


def stream_answer(
    prompt: str, img_url: str | None, thread_id: str, model: str | None = None
):
    """旧版纯文本流：仅转发正文，保留给旧客户端兼容。"""
    for event, data in stream_events(prompt, img_url, thread_id, model):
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
            if text:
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
            info = _summarize_tool_result(tool_name, _tool_output_text(msg))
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
