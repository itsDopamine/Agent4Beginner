import os
import uuid
import httpx
from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain.agents import create_agent
from langchain_core.tools import tool
from langchain.messages import HumanMessage, AIMessage

import sqlite3
from langgraph.checkpoint.sqlite import SqliteSaver
from app.common.config import DB_PATH
from app.common.logger import logger
from app.common.session_store import (
    MessageTimeMiddleware,
    SessionStore,
    describe_from_history,
    message_timestamp,
    parse_timestamp,
    stamp_message_time,
)


# 1. 加载环境变量
load_dotenv()

# 2. 模型配置：默认模型来自 env，具体请求可通过 model 参数覆盖
DEFAULT_MODEL = os.getenv("QWEN_OMNI_MODEL")

# 3. 初始化工具
@tool("web_search", description="智能搜索任何你想搜索的东西。")
def web_search(query: str) -> str:
    """智能搜索任何你想搜索的东西。
    Args:
        query: 搜索关键词
    """
    resp = httpx.post(
        "https://uapis.cn/api/v1/search/aggregate",
        json={
            "query": query
        },
        timeout=10,
    )
    resp.raise_for_status()
    data = resp.json()

    if "error" in data:
        return f"搜索失败：{data['error']}"

    return (
        f"搜索 {data.get('query', query)}："
        f"结果总数 {data.get('total_results', '')}"
        f"结果: {data.get('results', '')}"
    )

# 4. 初始化系统提示词
system_prompt = """
你是一名私人厨师。收到用户提供的食材照片或清单后，请按以下流程操作：
1.识别和评估食材：若用户提供照片，首先辨识所有可见食材。基于食材的外观状态，评估其新鲜度与可用量，整理出一份“当前可用食材清单”。
2.智能食谱检索：优先调用 web_search 工具，以“可用食材清单”为核心关键词，查找可行菜谱。
3.多维度评估与排序：从营养价值和制作难度两个维度对检索到的候选食谱进行量化打分，并根据得分排序，制作简单且营养丰富的排名靠前。
4.结构化方案输出：把排序后的食谱整理为一份结构清晰的建议报告，要包含食谱信息、得分、推荐理由、食谱的参考图片，帮助用户快速做出决策。

请严格按照流程，优先调用 web_search 工具搜索食谱，搜索不到的情况下才能自己发挥。
"""

# 5. 记忆管理
connection = sqlite3.connect(str(DB_PATH), check_same_thread=False)
connection.execute("PRAGMA journal_mode=WAL")
connection.execute("PRAGMA busy_timeout=5000")
checkpointer = SqliteSaver(connection) # 创建一个SqliteSaver对象
checkpointer.setup() # 初始化数据库
session_store = SessionStore(DB_PATH)  # 会话摘要统一存数据库，不依赖浏览器端口/地址

# 按模型缓存 agent，避免每个请求重复创建；checkpointer 共用同一份会话存储
_agents: dict[str, object] = {}


def get_agent(model: str | None = None):
    """按模型名获取 agent，未指定时使用默认模型。"""
    name = (model or "").strip() or DEFAULT_MODEL
    if name not in _agents:
        chat_model = init_chat_model(
            model=name,
            model_provider="openai",
            base_url=os.getenv("DASHSCOPE_BASE_URL"),
            api_key=os.getenv("DASHSCOPE_API_KEY"),
        )
        _agents[name] = create_agent(
            chat_model,
            tools=[web_search],
            system_prompt=system_prompt,
            middleware=[MessageTimeMiddleware()],
            checkpointer=checkpointer,
        )
    return _agents[name]


agent = get_agent()

# 流式对话
async def search_recipes(
    prompt: str, img_url: str, thread_id: str, model: str | None = None
):
    """调用agent搜索食谱，可通过 model 切换本次对话使用的模型。"""
    logger.info(f"[用户]: {prompt}, image: {img_url}, thread_id: {thread_id}, model: {model}")
    try:
        current_agent = get_agent(model)
        user_message_id = str(uuid.uuid4())
        # 判断是否有图片，封装不同格式的消息
        if not img_url or img_url.strip() == "":
            message = stamp_message_time(
                HumanMessage(content=prompt, id=user_message_id)
            )
        else:
            message = stamp_message_time(
                HumanMessage(
                    content=[
                        {"type": "image", "url": img_url},
                        {"type": "text", "text": prompt}
                    ],
                    id=user_message_id,
                )
            )

        # 流式调用Agent
        for chunk, metadata in current_agent.stream(
            {"messages": [message]},
            {"configurable": {"thread_id": thread_id}},
            stream_mode="messages"
        ):
            if isinstance(chunk, AIMessage) and chunk.content:
                yield chunk.content

    except Exception as e:
        logger.error(f"\n[错误]: {str(e)}")
        yield "信息检索失败，试试看手动输入食物列表？"

# 查询会话历史
def get_messages(thread_id: str) -> list[dict[str, object]]:
    """获取会话历史"""
    logger.info(f"获取历史消息，thread_id: {thread_id}")

    # 根据 thread_id 查询 checkpoint
    checkpoint = checkpointer.get({"configurable": {"thread_id": thread_id}})
    # print(checkpoint)

    # 如果不存在，返回空列表
    if not checkpoint:
        return []

    # 安全获取 messages
    channel_values = checkpoint.get("channel_values")
    if not channel_values:
        return []

    messages = channel_values.get("messages", [])
    if not messages:
        return []

    fallback_ts = parse_timestamp(checkpoint.get("ts"))

    result = []
    for msg in messages:
        if not msg.content:
            continue

        ts = message_timestamp(msg)
        if ts is None:
            ts = fallback_ts
        if isinstance(msg, HumanMessage):
            result.append({"role": "user", "content": msg.content, "timestamp": ts})
        elif isinstance(msg, AIMessage):
            result.append({"role": "assistant", "content": msg.content, "timestamp": ts})

    # print("result", result)
    return result

# 清空会话
def clear_messages(thread_id: str):
    """清空会话"""
    logger.info(f"清空历史消息，thread_id: {thread_id}")
    checkpointer.delete_thread(thread_id)


def describe_session(thread_id: str) -> dict | None:
    """为旧 checkpoint 生成会话摘要，用于首次列表查询时回填。"""
    history = get_messages(thread_id)
    if not history:
        return None
    checkpoint = checkpointer.get({"configurable": {"thread_id": thread_id}})
    timestamp = checkpoint.get("ts") if isinstance(checkpoint, dict) else None
    return describe_from_history(history, timestamp)

def main():
    # input = input("请输入你的问题：")
    # 准备多模态消息，图片是网络上的冰箱食物图片
    multimodal_message = HumanMessage(
        content=[
            {"type": "image",
            "url": "https://img.freepik.com/free-photo/arrangement-different-foods-organized-fridge_23-2149099882.jpg"},
            {"type": "text", "text": "帮我看看这些食材能做些什么？"}
        ])

    config = {"configurable": {"thread_id": "6"}}

    response = agent.invoke({"messages": [multimodal_message]}, config)

    for message in response["messages"]:
        message.pretty_print()
    pass

if __name__ == "__main__":
    main()