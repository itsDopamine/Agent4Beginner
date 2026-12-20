"""能力模式基类：ModeConfig 声明式差异 + BaseMode 模板方法流式契约。

- ModeConfig 是纯数据（dataclass），描述一个模式相对基础能力的差异项；
  用 dataclasses.replace 从 BASE_MODE_CONFIG 派生，零继承、零新类。
- BaseMode 定义 stream() 模板方法骨架：build_messages → invoke(astream) → translate。
  各模式可覆写 translate 表达事件差异；复杂模式（lore 的 RAG/取消清理/用量）
  可覆写整个 stream，复用基类的 build_messages/invoke 辅助。
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Callable

from langchain.agents import create_agent
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage

from shared.capabilities.context import ContextMiddleware
from shared.capabilities.middleware import (
    base_middleware,
    merge_middleware,
    optional_limit_middleware,
)
from shared.capabilities.models import ModelFactory, simple_model_factory
from shared.capabilities.prompts import build_system_prompt
from shared.capabilities.tools import merge_tools, web_search
from shared.common_logger import logger
from shared.db import AgentRuntime
from shared.schemas import ChatRequest
from shared.session_store import stamp_message_time
from shared.text import content_to_text, extract_reasoning

# 流式种类：text = 裸文本分片；events = 结构化 SSE event+data
STREAM_TEXT = "text"
STREAM_EVENTS = "events"


@dataclass(frozen=True)
class ModeConfig:
    """一个能力模式相对基础能力的声明式差异（纯数据）。"""

    key: str
    title: str
    domain_prompt: str = ""
    tools: tuple[Any, ...] = ()          # 额外工具；基础 web_search 自动并入
    extra_middleware: tuple[Any, ...] = ()  # 额外中间件（工厂：() -> list）
    model_factory: ModelFactory = simple_model_factory
    stream_kind: str = STREAM_TEXT
    enable_image: bool = False
    enable_context: bool = False         # 是否启用共享近期+各自摘要中间件
    context_schema: type | None = None
    default_error: str = "回答失败，请稍后再试。"
    use_reasoning_middleware: bool = False  # 是否把思考增量作为 thinking 事件输出

    def system_prompt(self) -> str:
        return build_system_prompt(self.domain_prompt)

    def build_tools(self) -> list[Any]:
        return merge_tools([web_search], list(self.tools))


# 基础默认配置：通用模式直接采用；专用模式用 replace 声明差异。
BASE_MODE_CONFIG = ModeConfig(key="general", title="通用助手")


class BaseMode:
    """能力模式运行时：按配置构造 agent，提供模板方法流式。

    每个模式实例由 orchestrator 按 key 创建并长期持有；agent 在该实例内按 model 缓存。
    """

    def __init__(self, config: ModeConfig, runtime: AgentRuntime):
        self.config = config
        self.runtime = runtime
        self._agents: dict[str, Any] = {}
        self._lock = asyncio.Lock()

    @property
    def key(self) -> str:
        return self.config.key

    def build_middleware(self) -> list[Any]:
        """基础中间件 + 可选限流 + 模式额外中间件 + 上下文中间件，按 name 去重。"""
        groups: list[list[Any]] = [base_middleware(), optional_limit_middleware()]
        if self.config.enable_context:
            groups.append([ContextMiddleware(self.runtime.session_store)])
        for factory in self.config.extra_middleware:
            groups.append(list(factory()) if callable(factory) else list(factory))
        return merge_middleware(*groups)

    def build_agent(self, model: str) -> Any:
        chat_model = self.config.model_factory(model)
        kwargs: dict[str, Any] = {
            "tools": self.config.build_tools(),
            "system_prompt": self.config.system_prompt(),
            "middleware": self.build_middleware(),
            "checkpointer": self.runtime.checkpointer,
        }
        if self.config.context_schema is not None:
            kwargs["context_schema"] = self.config.context_schema
        return create_agent(chat_model, **kwargs)

    async def get_agent(self, model: str | None) -> Any:
        from shared.config import DEFAULT_MODEL

        name = (model or "").strip() or DEFAULT_MODEL or ""
        if not name:
            raise RuntimeError("未配置默认模型")
        if name in self._agents:
            return self._agents[name]
        async with self._lock:
            if name not in self._agents:
                self._agents[name] = await asyncio.to_thread(self.build_agent, name)
            return self._agents[name]

    def build_messages(
        self, prompt: str, image_url: str | None = None, *, agent: str | None = None
    ) -> list[Any]:
        """封装一条带时间戳的用户消息；图片模式追加 image 块。"""
        msg_id = str(uuid.uuid4())
        agent_key = agent or self.config.key
        if self.config.enable_image and image_url and image_url.strip():
            content = [
                {"type": "image", "url": image_url},
                {"type": "text", "text": prompt},
            ]
        else:
            content = prompt
        message = HumanMessage(content=content, id=msg_id)
        message = stamp_message_time(message)
        # 给消息打 agent 标签：写入 additional_kwargs，随 checkpoint 持久化，
        # 供 get_messages / backfill_messages 还原模式归属。
        additional = dict(getattr(message, "additional_kwargs", {}) or {})
        additional["agent"] = agent_key
        message = message.model_copy(update={"additional_kwargs": additional})
        return [message]

    def build_config(self, thread_id: str, user_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": thread_id}}

    def build_context(self, user_id: str, agent: str | None = None) -> Any:
        """构造传给 astream 的 context；有 context_schema 时按其字段构造 dict。"""
        return {"user_id": user_id, "agent": agent or self.config.key}

    async def invoke(
        self,
        agent: Any,
        messages: list[Any],
        thread_config: dict[str, Any],
        context: Any,
    ) -> AsyncIterator[tuple[str, Any]]:
        """统一封装 astream(messages,tools) 迭代。"""
        iterator = agent.astream(
            {"messages": messages},
            thread_config,
            context=context,
            stream_mode=["messages", "tools"],
        ).__aiter__()
        while True:
            try:
                mode, data = await iterator.__anext__()
            except StopAsyncIteration:
                break
            yield mode, data

    def translate(self, mode: str, data: Any) -> list[tuple[str, Any]]:
        """把 (mode,data) 翻译为对外事件。基类默认只产 text（裸文本流）。"""
        if mode != "messages":
            return []
        chunk, _metadata = data
        if not isinstance(chunk, (AIMessage, AIMessageChunk)):
            return []
        text = content_to_text(chunk.content, join_sep="")
        if not text:
            return []
        return [("text", {"delta": text})]

    async def stream(self, request: ChatRequest, user_id: str) -> AsyncIterator[tuple[str, Any]]:
        """模板方法：prepare → invoke → translate → finalize。可整体覆写。"""
        agent = None
        answer_parts: list[str] = []
        try:
            agent = await self.get_agent(request.model)
            prompt = (request.message or "").strip()
            if not prompt and not request.regenerate:
                yield ("error", {"message": "消息不能为空"})
                return
            messages = [] if request.regenerate else self.build_messages(
                prompt, request.image_url, agent=self.config.key
            )
            thread_config = self.build_config(request.thread_id, user_id)
            context = self.build_context(user_id)
            async for mode, data in self.invoke(agent, messages, thread_config, context):
                for event, payload in self.translate(mode, data):
                    if event == "text":
                        answer_parts.append(payload.get("delta", ""))
                    yield (event, payload)
            answer_text = "".join(answer_parts).strip()
            if answer_text:
                await asyncio.to_thread(
                    self.runtime.session_store.record_answer,
                    user_id, request.thread_id, answer_text, None, self.config.key,
                )
            yield ("done", {"thread_id": request.thread_id})
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("%s 模式回答失败", self.config.key)
            yield ("error", {"message": self.friendly_error(exc)})

    def friendly_error(self, exc: BaseException) -> str:
        return self.config.default_error

    def get_messages(self, thread_id: str) -> list[dict[str, Any]]:
        """基础历史读取：checkpoint → messages → role/content/timestamp/agent。"""
        checkpoint = self.runtime.checkpointer.get({"configurable": {"thread_id": thread_id}})
        if not checkpoint:
            return []
        channel_values = checkpoint.get("channel_values") or {}
        messages = channel_values.get("messages", [])
        from shared.session_store import message_timestamp, parse_timestamp

        fallback_ts = parse_timestamp(checkpoint.get("ts"))
        result: list[dict[str, Any]] = []
        for msg in messages:
            text = content_to_text(msg.content, join_sep="")
            if not text:
                continue
            ts = message_timestamp(msg) or fallback_ts
            additional = getattr(msg, "additional_kwargs", {}) or {}
            msg_agent = str(additional.get("agent") or self.config.key)
            if isinstance(msg, HumanMessage):
                result.append({"role": "user", "content": msg.content, "timestamp": ts, "agent": msg_agent})
            elif isinstance(msg, (AIMessage, AIMessageChunk)):
                entry: dict[str, Any] = {"role": "assistant", "content": text, "timestamp": ts, "agent": msg_agent}
                if self.config.use_reasoning_middleware:
                    reasoning = extract_reasoning(msg)
                    if reasoning:
                        entry["thinking"] = reasoning
                result.append(entry)
        return result

    def clear_messages(self, thread_id: str) -> None:
        self.runtime.checkpointer.delete_thread(thread_id)

    def describe_session(self, thread_id: str) -> dict[str, Any] | None:
        from shared.session_store import describe_from_history

        history = self.get_messages(thread_id)
        if not history:
            return None
        checkpoint = self.runtime.checkpointer.get({"configurable": {"thread_id": thread_id}})
        timestamp = checkpoint.get("ts") if isinstance(checkpoint, dict) else None
        return describe_from_history(history, timestamp)


__all__ = [
    "STREAM_TEXT", "STREAM_EVENTS", "ModeConfig", "BASE_MODE_CONFIG", "BaseMode",
]
