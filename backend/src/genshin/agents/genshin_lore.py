"""原神世界观 Agent。

工具层用 retrieve_lore 接入 Milvus 知识库，web_search 兜底知识库外的问题；
会话状态存在独立的 genshin_chat.db，与私厨服务互不干扰。
"""

import os
import sqlite3

import httpx
from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langchain.messages import AIMessage, HumanMessage
from langchain_core.tools import tool
from langgraph.checkpoint.sqlite import SqliteSaver

from genshin.common.config import CHAT_DB_PATH, DEFAULT_MODEL
from genshin.common.logger import logger
from genshin.rag.retriever import retrieve


@tool(
    "retrieve_lore",
    description="从提瓦特/至冬资料库检索考据资料（PDF 正文、表格图、人物关系图）。回答世界观问题前必须先调用。",
)
def retrieve_lore(query: str) -> str:
    """检索本地知识库，返回带来源的资料片段。"""
    return retrieve(query)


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
    return (
        f"搜索 {data.get('query', query)}："
        f"结果总数 {data.get('total_results', '')}"
        f"结果: {data.get('results', '')}"
    )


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

connection = sqlite3.connect(str(CHAT_DB_PATH), check_same_thread=False)
connection.execute("PRAGMA journal_mode=WAL")
connection.execute("PRAGMA busy_timeout=5000")
checkpointer = SqliteSaver(connection)
checkpointer.setup()

_agents: dict[str, object] = {}


def get_agent(model: str | None = None):
    """按模型名缓存 agent，避免每个请求重复创建；checkpointer 共用同一份会话存储。"""
    name = (model or "").strip() or DEFAULT_MODEL
    if not name:
        raise RuntimeError("未配置默认模型（GENSHIN_DEFAULT_MODEL 或 QWEN4_MAX_MODEL）")
    if name not in _agents:
        chat_model = init_chat_model(
            model=name,
            model_provider="openai",
            base_url=os.getenv("DASHSCOPE_BASE_URL"),
            api_key=os.getenv("DASHSCOPE_API_KEY"),
        )
        _agents[name] = create_agent(
            chat_model,
            tools=[retrieve_lore, web_search],
            system_prompt=system_prompt,
            checkpointer=checkpointer,
        )
    return _agents[name]


def stream_answer(
    prompt: str, img_url: str | None, thread_id: str, model: str | None = None
):
    """流式回答；yield 裸文本分片，与私厨服务协议一致。"""
    logger.info("[用户]: %s, image: %s, thread_id: %s, model: %s", prompt, img_url, thread_id, model)
    try:
        agent = get_agent(model)
        if not img_url or not img_url.strip():
            message = HumanMessage(content=prompt)
        else:
            message = HumanMessage(content=[
                {"type": "image", "url": img_url},
                {"type": "text", "text": prompt},
            ])
        for chunk, _metadata in agent.stream(
            {"messages": [message]},
            {"configurable": {"thread_id": thread_id}},
            stream_mode="messages",
        ):
            if isinstance(chunk, AIMessage) and chunk.content:
                yield chunk.content
    except Exception as exc:
        logger.error("原神 Agent 回答失败: %s", exc)
        yield "考据失败，请稍后再试。"


def get_messages(thread_id: str) -> list[dict[str, str]]:
    checkpoint = checkpointer.get({"configurable": {"thread_id": thread_id}})
    if not checkpoint:
        return []
    channel_values = checkpoint.get("channel_values") or {}
    messages = channel_values.get("messages", [])
    result = []
    for msg in messages:
        if not msg.content:
            continue
        if isinstance(msg, HumanMessage):
            result.append({"role": "user", "content": msg.content})
        elif isinstance(msg, AIMessage):
            result.append({"role": "assistant", "content": msg.content})
    return result


def clear_messages(thread_id: str) -> None:
    checkpointer.delete_thread(thread_id)
