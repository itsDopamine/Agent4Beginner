"""能力模式基类：ModeConfig 声明式差异 + BaseMode 模板方法流式契约。

- ModeConfig 是纯数据（dataclass），描述一个模式相对基础能力的差异项；
  用 dataclasses.replace 从 BASE_MODE_CONFIG 派生，零继承、零新类。
- BaseMode 定义 stream() 模板方法骨架：build_messages → invoke(astream) → translate。
  各模式可覆写 translate 表达事件差异；复杂模式（genshin 的 RAG/取消清理/用量）
  可覆写整个 stream，复用基类的 build_messages/invoke 辅助。
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections import OrderedDict
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from langchain.agents import create_agent
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    HumanMessage,
    RemoveMessage,
    ToolMessage,
)
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from app.agent.citations import bind_registry
from app.agent.middleware import (
    base_middleware,
    merge_middleware,
)
from app.agent.middleware.context import ContextMiddleware
from app.agent.models import (
    ModelFactory,
    map_request_params,
    reasoning_model_factory,
)
from app.agent.prompts import build_system_prompt
from app.agent.state import StreamState
from app.agent.tools import merge_tools, web_search
from app.core.config import AGENT_CACHE_MAX_MODELS
from app.core.db import AgentRuntime
from app.core.logging import logger
from app.core.schemas import ChatRequest
from app.core.session_store import stamp_message_time
from app.core.text import content_to_text, extract_query, extract_reasoning
from app.core.thread_key import scoped_thread_id

# ---- 历史消息通用解析：token 用量、思考、工具步骤与来源 ----
# 所有模式共用同一 checkpointer；历史读取统一还原这些字段，
# 否则前端消息底部的用量与来源入口在刷新/切换会话后消失。

_LIMIT_NOTICE_PREFIXES = (
    "Model call limit", "Model call limits exceeded",
    "Tool call limit reached", "Tool call limit exceeded",
    "Execution stopped before",
)


def _is_limit_notice(text: str) -> bool:
    return text.strip().startswith(_LIMIT_NOTICE_PREFIXES)


def _model_name(message: Any) -> str:
    """从消息元数据取出实际处理的模型名，供前端标注（不同模型行为差异可追溯）。"""
    metadata = getattr(message, "response_metadata", None) or {}
    if isinstance(metadata, dict):
        name = metadata.get("model_name") or metadata.get("model")
        if isinstance(name, str) and name.strip():
            return name.strip()
    return ""


def _safe_args(value: Any) -> dict[str, Any]:
    """把工具调用参数规整为可展示、可 JSON 序列化的字典（agent 轨迹的一部分）。"""
    if not isinstance(value, dict):
        return {"input": str(value)} if value not in (None, "") else {}
    result: dict[str, Any] = {}
    for key, item in value.items():
        if isinstance(item, (str, int, float, bool)) or item is None:
            result[str(key)] = item
        elif isinstance(item, (list, dict)):
            result[str(key)] = item
        else:
            result[str(key)] = str(item)
    return result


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
    # ref 是模型引用与前端展示共用的编号，必须随来源一起透传；兼容旧数据缺字段。
    ref = item.get("ref")
    if isinstance(ref, int) and ref > 0:
        result["ref"] = ref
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
        # 新数据用 ref 作唯一键（同文档不同片段也应各自保留）；旧数据无 ref 时回退内容键。
        ref = normalized.get("ref")
        key: Any = ("ref", ref) if ref is not None else (
            "content", normalized.get("source"), normalized.get("location"),
            normalized.get("chunk_index"), normalized.get("url"),
        )
        if key in seen:
            continue
        seen.add(key)
        result.append(normalized)
    return result


def _summarize_tool_result(
    tool_name: str, content: str, artifact: Any = None
) -> dict[str, Any]:
    """把工具结果规范化为统一的步骤摘要。

    工具通过 artifact 自描述 status/summary/total/shown（见 tools.py、genshin.py），
    本函数只做通用归一：既不知道有哪些工具，也不解析工具专属文案。这样新增工具
    无需改基类，旧数据/第三方工具缺字段时用正文兜底，保持鲁棒。
    """
    text = content.strip()
    if text.startswith("Tool call limit exceeded") or text.startswith("Execution stopped before"):
        return {"status": "error", "summary": "已达单轮工具调用上限", "sources": [], "result": text}

    artifact_dict = artifact if isinstance(artifact, dict) else {}
    sources = _sources_from_artifact(artifact)
    result: dict[str, Any] = {
        "status": "error" if artifact_dict.get("status") == "error" else "done",
        "summary": "",
        "sources": sources[:8],
        # 工具返回的原始正文属于 agent 轨迹，必须保留供前端展开查看；
        # 工具侧已按各自预算裁剪过，这里不再二次截断。
        "result": text,
    }
    for key in ("total", "shown"):
        value = artifact_dict.get(key)
        if isinstance(value, (int, float)):
            result[key] = int(value)

    summary = artifact_dict.get("summary")
    if isinstance(summary, str) and summary.strip():
        result["summary"] = summary.strip()[:120]
    else:
        # 兜底：纯文本正文（兼容旧 checkpoint 与未声明摘要的工具）
        if text.startswith("搜索失败"):
            result["status"] = "error"
            result["summary"] = text[:120]
        else:
            result["summary"] = text[:120] or "已完成"
    return result


def _tool_output_text(output: Any) -> str:
    if isinstance(output, str):
        return output
    content = getattr(output, "content", None)
    if content is not None:
        return content_to_text(content) or str(content)
    if isinstance(output, dict):
        return content_to_text(output.get("content")) or str(output.get("content") or "")
    return str(output)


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
    # 默认用保留思考字段的模型工厂：思考/用量属于基础能力，所有模式都该拿到
    model_factory: ModelFactory = reasoning_model_factory(stream_usage=True)
    # 默认结构化事件流：思考/工具/来源/用量对所有模式统一产出
    stream_kind: str = STREAM_EVENTS
    enable_image: bool = False
    context_schema: type | None = None
    default_error: str = "回答失败，请稍后再试。"

    def system_prompt(self) -> str:
        # 领域段从 prompts/<key>.md 加载；domain_prompt 仅作为显式覆盖（兼容旧用法）。
        return build_system_prompt(self.domain_prompt, key=self.key)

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
        # agent 按模型名缓存，按 LRU 收敛（见 _evict_agents）。
        self._agents: OrderedDict[str, Any] = OrderedDict()
        self._lock = asyncio.Lock()

    @property
    def key(self) -> str:
        return self.config.key

    def build_middleware(self) -> list[Any]:
        """基础中间件 + 上下文/记忆中间件 + 模式额外中间件，按 name 去重。

        循环控制、上下文裁剪、记忆摘要都是 agent 运行基础设施，对所有模式无条件
        启用，不是模式可选装饰；模式只能通过 extra_middleware 追加自己的专属能力。
        """
        groups: list[list[Any]] = [
            base_middleware(),
            [ContextMiddleware(self.runtime.session_store)],
        ]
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
        from app.core.config import DEFAULT_MODEL

        name = (model or "").strip() or DEFAULT_MODEL or ""
        if not name:
            raise RuntimeError("未配置默认模型")
        if name in self._agents:
            # 命中后移到队尾，队首的就是最久没用的（LRU）。
            self._agents.move_to_end(name)
            return self._agents[name]
        async with self._lock:
            if name not in self._agents:
                self._agents[name] = await asyncio.to_thread(self.build_agent, name)
                self._evict_agents()
            self._agents.move_to_end(name)
            return self._agents[name]

    def _evict_agents(self) -> None:
        """agent 缓存按 LRU 收敛，避免任意模型名把内存撑爆。"""
        limit = AGENT_CACHE_MAX_MODELS
        while len(self._agents) > limit:
            self._agents.popitem(last=False)

    def build_messages(
        self, prompt: str, image_url: str | None = None, *, agent: str | None = None
    ) -> list[Any]:
        """封装一条带时间戳的用户消息；图片模式追加 image 块。"""
        msg_id = str(uuid.uuid4())
        agent_key = agent or self.config.key
        content: str | list[str | dict[str, Any]]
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

    def build_config(self, user_id: str, thread_id: str) -> dict[str, Any]:
        """构造 LangGraph 的线程配置。

        checkpoint 表只有 thread_id 一个键，没有用户维度，所以这里用
        「用户 + 会话」复合键：别的用户即便知道 thread_id，也只会写到自己的
        命名空间，读取时同样取不到对方的数据（见 app.core.thread_key）。
        """
        return {
            "configurable": {"thread_id": scoped_thread_id(user_id, thread_id)}
        }

    @staticmethod
    def _last_human_index(messages: list[Any]) -> int | None:
        """倒序找最后一条 HumanMessage 的下标，供重置/取消清理共用。"""
        for i in range(len(messages) - 1, -1, -1):
            if isinstance(messages[i], HumanMessage):
                return i
        return None

    async def _reset_tail(self, agent: Any, config: dict[str, Any]) -> None:
        """重新生成时清掉最后一条人类消息之后的旧回答，避免脏尾部干扰。"""
        snapshot = await agent.aget_state(config)
        messages = list((snapshot.values or {}).get("messages") or []) if snapshot else []
        last_human = self._last_human_index(messages)
        if last_human is None:
            return
        await agent.aupdate_state(
            config,
            {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *messages[: last_human + 1]]},
        )

    async def _cleanup_after_cancel(self, agent: Any, config: dict[str, Any]) -> None:
        """取消后清掉不完整的回答尾部（有 tool_calls 却无结果时）。

        所有模式统一：避免残留脏 checkpoint 靠 LangGraph 兜底修复。用异步 API，
        不在事件循环里做阻塞同步调用。
        """
        try:
            snapshot = await agent.aget_state(config)
            messages = list((snapshot.values or {}).get("messages") or []) if snapshot else []
            last_human = self._last_human_index(messages)
            if last_human is None:
                return
            tail = messages[last_human + 1:]
            if not tail:
                return
            last = tail[-1]
            if isinstance(last, AIMessage) and not last.tool_calls and content_to_text(last.content).strip():
                return
            await agent.aupdate_state(
                config,
                {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *messages[: last_human + 1]]},
            )
        except Exception:
            logger.exception("清理取消状态失败")

    def build_context(
        self, user_id: str, agent: str | None = None, enable_thinking: bool | None = None
    ) -> Any:
        """构造传给 astream 的 context；有 context_schema 时按其字段构造 dict。

        请求级参数经 map_request_params() 映射为当前网关的扩展字段，
        ExtraBodyMiddleware 只做透传注入。新增开关时改映射函数即可。
        """
        return {
            "user_id": user_id,
            "agent": agent or self.config.key,
            "extra_body": map_request_params(enable_thinking=enable_thinking),
        }

    async def invoke(
        self,
        agent: Any,
        messages: list[Any],
        thread_config: dict[str, Any],
        context: Any,
    ) -> AsyncIterator[tuple[str, Any]]:
        """统一封装 astream(messages,tools) 迭代。

        每次请求开始时绑定全新的引用编号分配器：本轮所有工具产出的来源共享同一
        编号空间，编号才不会跨轮次/跨请求串号。ContextVar 随 await 链与 to_thread
        传到工具内部，工具无需新增参数。
        """
        bind_registry()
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

    def _settle_message(self, state: StreamState, finish: str) -> list[tuple[str, Any]]:
        """结算一条已结束的 AI 消息：按 finish_reason 决定正文/思考的归属。

        正文/思考在流式过程中已按 token 实时下发（见 translate_chunk）；这里只补齐
        未下发的部分，并在确认是工具消息时撤回误下发的导语/思考。

        - finish=tool_calls：这条消息触发工具。正文作为调用导语(note)、思考作为批次前置
          暂存，等随后的 tool-started 取走；若流式期间误下发过，发 reset 让前端清空。
        - 其它（stop 等）：这条是最终回答。补齐未下发的思考/正文，正文入 answer_parts 落库。
        """
        events: list[tuple[str, Any]] = []
        text = "".join(state.msg_text)
        reasoning = "".join(state.msg_reasoning)
        if finish == "tool_calls":
            state.settled_note = text
            state.settled_thinking = reasoning
            if state.live_streamed:
                events.append(("reset", {}))
        else:
            if reasoning and not state.live_streamed:
                events.append(("thinking", {"delta": reasoning}))
            if text and not state.suppress_text:
                if _is_limit_notice(text) or any(p in text for p in _LIMIT_NOTICE_PREFIXES):
                    state.suppress_text = True
                if not state.suppress_text:
                    state.answer_parts.append(text)
                    if not state.live_streamed:
                        events.append(("text", {"delta": text}))
        state.msg_text, state.msg_reasoning = [], []
        state.live_streamed = False
        state.msg_has_tool_calls = False
        return events

    def translate_chunk(
        self, mode: str, data: Any, state: StreamState
    ) -> list[tuple[str, Any]]:
        """把一次 astream 产出翻译为对外事件（基础能力）。

        思考增量、token 用量、工具调用与来源对所有模式一视同仁：
        模型返回了就翻译、就下发。裸文本流会过滤掉非 text 事件，
        结构化事件流则原样透传。各模式无需重复实现这段翻译。
        """
        events: list[tuple[str, Any]] = []
        if mode == "messages":
            chunk, _metadata = data
            if not isinstance(chunk, (AIMessage, AIMessageChunk)):
                return events
            call_key = str(getattr(chunk, "id", "") or f"call_{state.call_seq}")
            state.call_started.setdefault(call_key, time.perf_counter())
            model_name = _model_name(chunk)
            if model_name:
                state.model = model_name
            usage = _usage_from_metadata(getattr(chunk, "usage_metadata", None))
            if usage:
                state.usage_by_call[call_key] = usage
                total = _sum_usage(list(state.usage_by_call.values()))
                total["calls"] = len(state.usage_by_call)
                events.append(("usage", total))
            # 按 message id 分段：id 变化意味着上一条消息结束，先结算上一条。
            chunk_id = str(getattr(chunk, "id", "") or "")
            if state.msg_id and chunk_id and chunk_id != state.msg_id:
                events.extend(self._settle_message(state, ""))
                state.msg_id = chunk_id
            elif not state.msg_id:
                state.msg_id = chunk_id

            # 这条消息一旦出现工具调用，其正文便是调用导语而非回答；标记后在 finish 转 note。
            if getattr(chunk, "tool_call_chunks", None):
                state.msg_has_tool_calls = True
            # finish 与正文可能同块到达，先判定归属再决定是否实时下发。
            finish = str((getattr(chunk, "response_metadata", {}) or {}).get("finish_reason") or "")

            reasoning = extract_reasoning(chunk)
            if reasoning:
                state.msg_reasoning.append(reasoning)
            text = content_to_text(chunk.content, join_sep="")
            if text:
                state.msg_text.append(text)

            # 尚未出现工具调用、且不是工具消息收尾时，按 token 实时下发思考与正文，
            # 恢复逐 token 流式体验；若随后确认是工具消息，finish 时发 reset 撤回。
            if (
                not state.msg_has_tool_calls
                and finish != "tool_calls"
                and not state.suppress_text
            ):
                if reasoning:
                    events.append(("thinking", {"delta": reasoning}))
                    state.live_streamed = True
                if text:
                    events.append(("text", {"delta": text}))
                    state.live_streamed = True

            # finish_reason 到达即可判定这条消息归属（工具消息 vs 最终回答）。
            if finish:
                events.extend(self._settle_message(state, finish))
                state.msg_id = ""
        elif mode == "tools":
            event_name = data.get("event")
            if event_name == "tool-started":
                state.call_seq += 1
                call_id = str(data.get("tool_call_id") or "")
                tool_name = str(data.get("tool_name") or "")
                raw_args = data.get("input")
                state.pending_tools[call_id] = {
                    "name": tool_name, "started": time.perf_counter()
                }
                # 一段思考可能触发一批工具调用。工具消息在 finish_reason 时已结算，
                # 思考/导语暂存在 settled_*；首个 tool_start 取走它们开启一个新批次，
                # 独立下发一次思考；同批后续工具沿用 current_batch_id，不重复携带。
                # 兼容旧路径：若 settled 为空则回退到逐块缓存的 pending_reasoning。
                reasoning = state.settled_thinking or "".join(state.pending_reasoning)
                note = state.settled_note
                if reasoning:
                    state.thought_batch_seq += 1
                    state.current_batch_id = f"tb-{state.thought_batch_seq}"
                    state.settled_thinking = ""
                    state.pending_reasoning = []
                    events.append(("thought_group", {
                        "id": state.current_batch_id, "text": reasoning,
                    }))
                payload: dict[str, Any] = {
                    "id": call_id, "name": tool_name,
                    "query": extract_query(raw_args),
                    "args": _safe_args(raw_args),
                    "batch_id": state.current_batch_id,
                }
                if note:
                    payload["note"] = note
                    state.settled_note = ""
                events.append(("tool_start", payload))
            elif event_name in ("tool-finished", "tool-error"):
                call_id = str(data.get("tool_call_id") or "")
                pending = state.pending_tools.pop(call_id, {})
                output = data.get("output")
                tool_name = str(getattr(output, "name", None) or pending.get("name") or "")
                started = pending.get("started")
                duration_ms = int((time.perf_counter() - started) * 1000) if started else 0
                if event_name == "tool-error":
                    message = str(data.get("message") or "")
                    result = {
                        "status": "error",
                        "summary": f"工具执行失败：{message[:120]}",
                        "sources": [],
                        "result": message,
                    }
                else:
                    result = _summarize_tool_result(
                        tool_name, _tool_output_text(output),
                        artifact=getattr(output, "artifact", None),
                    )
                tool_end_payload: dict[str, Any] = {
                    "id": call_id, "name": tool_name, "status": result["status"],
                    "duration_ms": duration_ms, "summary": result["summary"],
                    "sources": result["sources"], "result": result.get("result", ""),
                }
                for key in ("total", "shown"):
                    if key in result:
                        tool_end_payload[key] = result[key]
                events.append(("tool_end", tool_end_payload))
        return events

    def translate(self, mode: str, data: Any) -> list[tuple[str, Any]]:
        """兼容旧签名：无状态地翻译单块，只产 text。新代码走 translate_chunk。"""
        chunk, _metadata = data
        if mode != "messages" or not isinstance(chunk, (AIMessage, AIMessageChunk)):
            return []
        text = content_to_text(chunk.content, join_sep="")
        return [("text", {"delta": text})] if text else []

    def settle_pending(self, state: StreamState) -> list[tuple[str, Any]]:
        """流结束时的收尾兜底：结算尚未收尾的消息与残留思考。

        模型未按 finish_reason 正常收尾（被限流中断、连接被掐断）时，正文/思考
        会静默丢失；这里统一补齐。各模式覆写 stream 时复用本方法，不要各写一份。
        """
        events: list[tuple[str, Any]] = []
        if state.msg_id or state.msg_text or state.msg_reasoning:
            events.extend(self._settle_message(state, ""))
            state.msg_id = ""
        if state.pending_reasoning:
            events.append(("thinking", {"delta": "".join(state.pending_reasoning)}))
            state.pending_reasoning.clear()
        return events

    async def stream(self, request: ChatRequest, user_id: str) -> AsyncIterator[tuple[str, Any]]:
        """模板方法：prepare → invoke → translate → finalize。

        所有模式统一走完整事件流翻译（思考/工具/来源/用量），由 stream_kind
        决定对外形态：text 只透传正文，events 透传全部事件。
        """
        agent = None
        state = StreamState()
        started_at = time.perf_counter()
        try:
            agent = await self.get_agent(request.model)
            thread_config = self.build_config(user_id, request.thread_id)
            prompt = (request.message or "").strip()
            if not prompt and not request.regenerate:
                yield ("error", {"message": "消息不能为空"})
                return
            if request.regenerate:
                await self._reset_tail(agent, thread_config)
                messages: list[Any] = []
            else:
                messages = self.build_messages(
                    prompt, request.image_url, agent=self.config.key
                )
            context = self.build_context(user_id, enable_thinking=request.enable_thinking)
            async for mode, data in self.invoke(agent, messages, thread_config, context):
                for event, payload in self.translate_chunk(mode, data, state):
                    yield (event, payload)
            # 收尾兜底：流结束时尚未结算的消息（模型未按 finish_reason 正常收尾，
            # 如被限流中断）按最终回答结算，避免正文/思考静默丢失。
            for event, payload in self.settle_pending(state):
                yield (event, payload)
            answer_text = "".join(state.answer_parts).strip()
            if answer_text:
                await asyncio.to_thread(
                    self.runtime.session_store.record_answer,
                    user_id, request.thread_id, answer_text, None, self.config.key,
                )
            logger.info(
                "%s 回答完成: thread=%s 工具=%s 耗时=%.2fs",
                self.config.key, request.thread_id, state.call_seq,
                time.perf_counter() - started_at,
            )
            yield ("done", {"thread_id": request.thread_id, "model": state.model})
        except asyncio.CancelledError:
            if agent is not None:
                await self._cleanup_after_cancel(
                    agent, self.build_config(user_id, request.thread_id)
                )
            raise
        except Exception as exc:
            logger.exception("%s 模式回答失败", self.config.key)
            yield ("error", {"message": self.friendly_error(exc)})

    def friendly_error(self, exc: BaseException) -> str:
        return self.config.default_error

    def get_messages(self, user_id: str, thread_id: str) -> list[dict[str, Any]]:
        """通用历史读取：还原角色、模式、思考、工具步骤/来源与 token 用量。

        所有模式共用同一 checkpointer，历史接口也统一走基类读取器；
        用量/思考/步骤/来源属于通用展示能力，不能只由某个模式自己还原。
        读取用用户维度复合键，只能取到本用户自己的会话。
        """
        checkpoint = self.runtime.checkpointer.get(
            {"configurable": {"thread_id": scoped_thread_id(user_id, thread_id)}}
        )
        if not checkpoint:
            return []
        channel_values = checkpoint.get("channel_values") or {}
        messages = channel_values.get("messages", [])
        from app.core.session_store import message_timestamp, parse_timestamp

        fallback_ts = parse_timestamp(checkpoint.get("ts"))
        result: list[dict[str, Any]] = []
        pending_steps: list[dict[str, Any]] = []
        step_map: dict[str, dict[str, Any]] = {}
        # 思考批次：一次模型输出里的 reasoning 是整体思考，连同该次输出触发的一批
        # 工具调用组成一个批次。历史还原与流式翻译产出同一结构，前端据此渲染。
        pending_thought_groups: list[dict[str, Any]] = []
        thought_seq = 0
        pending_usage: list[dict[str, int]] = []
        pending_model = ""

        for msg in messages:
            ts = message_timestamp(msg) or fallback_ts
            additional = getattr(msg, "additional_kwargs", {}) or {}
            msg_agent = str(additional.get("agent") or self.config.key)

            if isinstance(msg, HumanMessage):
                if msg.content:
                    result.append({
                        "role": "user", "content": msg.content,
                        "timestamp": ts, "agent": msg_agent,
                    })
                pending_steps, step_map, pending_usage = [], {}, []
                pending_thought_groups, thought_seq = [], 0
                pending_model = ""

            elif isinstance(msg, (AIMessage, AIMessageChunk)):
                usage = _usage_from_metadata(getattr(msg, "usage_metadata", None))
                if usage:
                    pending_usage.append(usage)
                # 一条回答可能多轮模型调用；取最后一次的 model 作为这条消息的处理模型。
                model_name = _model_name(msg)
                if model_name:
                    pending_model = model_name
                reasoning = extract_reasoning(msg)
                tool_calls = msg.tool_calls or []
                if tool_calls:
                    # 一条 AI 消息 = 一次模型输出，其中 reasoning 与多个 tool_calls 同时
                    # 出现。把它还原成一个思考批次：思考只存一次，关联本批全部工具 id；
                    # 各步骤只带 batch_id，不内嵌思考，避免被误读成"某一步的思考"。
                    batch_id = ""
                    if reasoning:
                        thought_seq += 1
                        batch_id = f"tb-{thought_seq}"
                        pending_thought_groups.append({
                            "id": batch_id,
                            "text": reasoning,
                            "tool_ids": [str(tc.get("id") or "") for tc in tool_calls],
                        })
                    steps_this_turn: list[dict[str, Any]] = []
                    for tool_call in tool_calls:
                        step: dict[str, Any] = {
                            "id": str(tool_call.get("id") or ""),
                            "name": str(tool_call.get("name") or ""),
                            "query": extract_query(tool_call.get("args")),
                            "args": _safe_args(tool_call.get("args")),
                            "status": "done",
                        }
                        if batch_id:
                            step["batch_id"] = batch_id
                        steps_this_turn.append(step)
                        pending_steps.append(step)
                        if step["id"]:
                            step_map[step["id"]] = step

                    text = content_to_text(msg.content, join_sep="")
                    if text and not _is_limit_notice(text):
                        # 调用工具时同消息里的正文作为调用说明挂到本轮步骤。
                        for step in steps_this_turn:
                            step["note"] = text
                else:
                    text = content_to_text(msg.content, join_sep="")
                    if text and not _is_limit_notice(text):
                        # 无工具调用的正文到达：本轮答完，这条消息的思考是"最终回答前思考"。
                        entry: dict[str, Any] = {
                            "role": "assistant", "content": text,
                            "timestamp": ts, "agent": msg_agent,
                        }
                        if reasoning:
                            entry["thinking"] = reasoning
                        if pending_thought_groups:
                            entry["thought_groups"] = pending_thought_groups
                        if pending_steps:
                            entry["steps"] = [dict(step) for step in pending_steps]
                        if pending_usage:
                            total = _sum_usage(pending_usage)
                            total["calls"] = len(pending_usage)
                            entry["usage"] = total
                        if pending_model:
                            entry["model"] = pending_model
                        result.append(entry)
                        pending_steps, step_map, pending_usage = [], {}, []
                        pending_thought_groups, thought_seq = [], 0
                        pending_model = ""

            elif isinstance(msg, ToolMessage):
                matched = step_map.get(str(msg.tool_call_id or ""))
                if matched is None:
                    continue
                info = _summarize_tool_result(
                    str(msg.name or matched["name"]),
                    _tool_output_text(msg),
                    artifact=getattr(msg, "artifact", None),
                )
                matched["status"] = info["status"]
                matched["summary"] = info["summary"]
                matched["result"] = info.get("result", "")
                if info["sources"]:
                    matched["sources"] = info["sources"]
        return result

    def clear_messages(self, user_id: str, thread_id: str) -> None:
        """删除本用户该会话的 checkpoint（含 writes），不动别人的命名空间。"""
        self.runtime.checkpointer.delete_thread(scoped_thread_id(user_id, thread_id))

    def describe_session(self, user_id: str, thread_id: str) -> dict[str, Any] | None:
        from app.core.session_store import describe_from_history

        history = self.get_messages(user_id, thread_id)
        if not history:
            return None
        checkpoint = self.runtime.checkpointer.get(
            {"configurable": {"thread_id": scoped_thread_id(user_id, thread_id)}}
        )
        timestamp = checkpoint.get("ts") if isinstance(checkpoint, dict) else None
        return describe_from_history(history, timestamp)


__all__ = [
    "STREAM_TEXT", "STREAM_EVENTS", "ModeConfig", "BASE_MODE_CONFIG", "BaseMode",
    "StreamState",
]
