"""上下文组装能力：共享近期原文 + 只注入当前模式摘要。

核心语义（用户已确认）：
- 近 N 轮对话原文对所有模式共享（模型能看到刚才另一个模式说了什么）；
- 更早历史按 (thread_id, agent) 各自摘要，切到某模式时**只注入当前模式的摘要**，
  其他模式的更早内容不进上下文（干净、省 token）。

只改写发给模型的 ModelRequest，不改 LangGraph checkpoint，前端历史回放仍拿完整内容。
模式身份从 ModelRequest.runtime.context 的 agent 字段读取（由编排层注入）。
"""

from __future__ import annotations

import asyncio
import os
import re
import threading
import time
from typing import Any

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from app.core import config as app_config
from app.core.logging import logger
from app.core.text import content_to_text
from app.core.thread_key import unscoped_thread_id

# 来源标注行：匹配形如「[3] 来源：文件名（p.12）」或旧格式「【3】来源：文件名 p.12」，
# 用于压缩历史工具结果时保留引用行。只约定"方括号序号 + 来源字样"这一通用结构，
# 不绑定具体工具或模式；[n] 与来源 ref 是同一编号体系（见 citations.py）。
_SOURCE_HEADER_RE = re.compile(r"^(?:【\d+】|\[\d+\])\s*来源[:：].+$", re.MULTILINE)
_FAILURE_TTL_SECONDS = 600


def context_value(context: Any, name: str, default: Any = None) -> Any:
    """统一读取 runtime.context 字段，兼容 dict 与 dataclass 两种形状。

    新模式可以传裸 dict 或 AgentContext 对象，所有中间件/工具都走这里，
    不再各自写 isinstance 分支；这是 context 形状兼容的单一事实源。
    """
    if isinstance(context, dict):
        return context.get(name, default)
    if context is not None:
        return getattr(context, name, default)
    return default


def context_field(context: Any, name: str, default: str = "") -> str:
    """context_value 的字符串版本。"""
    value = context_value(context, name)
    return str(value) if value is not None else default


def _clip_text(text: str, limit: int, note: str) -> str:
    if limit <= 0 or len(text) <= limit:
        return text
    return text[:limit].rstrip() + f"\n…（{note}，原 {len(text)} 字）"


def _compact_tool_content(tool_name: str, text: str) -> str:
    headers = _SOURCE_HEADER_RE.findall(text)
    body = "\n".join(headers[:2])[:240] if headers else " ".join(text.split())[:120]
    prefix = f"[较早的{tool_name or '工具'}结果已压缩，原文 {len(text)} 字]"
    return f"{prefix}\n{body}".strip()


def _turn_answer(turn: list[Any]) -> str:
    for msg in reversed(turn[1:]):
        if isinstance(msg, AIMessage) and not msg.tool_calls:
            text = content_to_text(msg.content).strip()
            if text:
                return text
    return ""


def _turn_agent(turn: list[Any]) -> str:
    """取一轮的 agent 归属：以该轮首条 HumanMessage 的 agent 标签为准。"""
    if not turn:
        return "general"
    additional = getattr(turn[0], "additional_kwargs", {}) or {}
    return str(additional.get("agent") or "general")


def _filter_turns_by_agent(turns: list[list[Any]], agent: str) -> list[list[Any]]:
    """早期历史只保留当前模式的轮次，避免把其他模式的旧对话注入摘要。"""
    if not agent:
        return turns
    return [turn for turn in turns if _turn_agent(turn) == agent]


def _split_turns(messages: list[Any]) -> list[list[Any]]:
    turns: list[list[Any]] = []
    for msg in messages:
        if isinstance(msg, HumanMessage):
            turns.append([msg])
        elif turns:
            turns[-1].append(msg)
    return turns


def _older_turns(messages: list[Any], max_recent: int, agent: str = "") -> list[list[Any]]:
    human_indices = [
        idx for idx, msg in enumerate(messages) if isinstance(msg, HumanMessage)
    ]
    if not human_indices:
        return []
    prior_turns = _split_turns(messages[: human_indices[-1]])
    older = prior_turns[:-max_recent] if max_recent > 0 else prior_turns
    return _filter_turns_by_agent(older, agent)


def _rule_digest(older_turns: list[list[Any]], max_chars: int) -> list[str]:
    entries: list[str] = []
    used = 0
    for turn in reversed(older_turns):
        if max_chars <= 0:
            break
        user_text = " ".join(content_to_text(turn[0].content).split())[:80]
        answer_text = " ".join(_turn_answer(turn).split())[:160]
        entry = f"- 用户：{user_text}"
        if answer_text:
            entry += f"｜助手：{answer_text}"
        if used + len(entry) + 1 > max_chars:
            if not entries:
                entries.append(entry[:max_chars])
            break
        entries.append(entry)
        used += len(entry) + 1
    entries.reverse()
    return entries


def _trim_reasoning(msg: AIMessage) -> AIMessage:
    """裁剪中间工具轮 AIMessage 的思考字段。

    思考内容主要用于前端展示，回传给模型对后续作答无益；循环累积时它们是隐形的
    token 放大器。只裁 additional_kwargs 里的字符串字段，不动 content/tool_calls，
    避免破坏 tool_call_id 对应关系。
    """
    limit = app_config.REASONING_MAX_CHARS
    if limit <= 0:
        return msg
    additional = getattr(msg, "additional_kwargs", None) or {}
    patched: dict[str, Any] | None = None
    for key in ("reasoning_content", "reasoning"):
        value = additional.get(key)
        if isinstance(value, str) and len(value) > limit:
            if patched is None:
                patched = dict(additional)
            patched[key] = value[:limit].rstrip() + "…（思考已截断）"
    if patched is None:
        return msg
    return msg.model_copy(update={"additional_kwargs": patched})


def _trim_current_turn(messages: list[Any], tool_budget: int) -> list[Any]:
    trimmed: list[Any] = []
    for msg in messages:
        if isinstance(msg, ToolMessage):
            text = content_to_text(msg.content)
            # 预算统一在 app.core.config；工具名仅用于选默认预算，不绑定模式。
            if msg.name == "web_search":
                limit = app_config.WEB_SEARCH_MAX_CHARS
            else:
                limit = app_config.TOOL_RESULT_MAX_CHARS
            clipped = _clip_text(text, limit, "工具结果过长已截断")
            trimmed.append(
                msg.model_copy(update={"content": clipped}) if clipped != text else msg
            )
        elif isinstance(msg, AIMessage) and msg.tool_calls:
            # 只有发起工具调用的中间 AIMessage 需要裁思考；最终回答的思考保留给用户看。
            trimmed.append(_trim_reasoning(msg))
        else:
            trimmed.append(msg)
    if tool_budget > 0:
        entries = [(i, m) for i, m in enumerate(trimmed) if isinstance(m, ToolMessage)]
        used = sum(len(content_to_text(m.content)) for _, m in entries)
        for idx, msg in entries:
            if used <= tool_budget:
                break
            text = content_to_text(msg.content)
            compact = _compact_tool_content(msg.name or "", text)
            if len(compact) >= len(text):
                continue
            trimmed[idx] = msg.model_copy(update={"content": compact})
            used -= len(text) - len(compact)
    return trimmed


def trim_messages_for_model(
    messages: list[Any],
    system_message: SystemMessage | None = None,
    *,
    llm_summary: str | None = None,
    agent: str = "",
) -> tuple[list[Any], SystemMessage | None]:
    """构造本次模型调用实际使用的消息列表与系统提示。

    agent 非空时，较早轮次只保留当前模式自己的，近期 N 轮原文仍跨模式共享。
    """
    max_recent = app_config.HISTORY_MAX_TURNS
    answer_max = app_config.HISTORY_ANSWER_MAX_CHARS
    digest_max = app_config.HISTORY_DIGEST_MAX_CHARS
    tool_budget = app_config.CURRENT_TURN_TOOL_BUDGET_CHARS

    human_indices = [
        idx for idx, msg in enumerate(messages) if isinstance(msg, HumanMessage)
    ]
    if not human_indices:
        return _trim_current_turn(list(messages), tool_budget), system_message

    current_start = human_indices[-1]
    prior_turns = _split_turns(messages[:current_start])
    current_messages = messages[current_start:]
    if max_recent > 0:
        older_turns = prior_turns[:-max_recent]
        recent_turns = prior_turns[-max_recent:]
    else:
        older_turns, recent_turns = prior_turns, []
    older_turns = _filter_turns_by_agent(older_turns, agent)

    digest_text = ""
    if older_turns and llm_summary and llm_summary.strip():
        digest_text = (
            "以下是更早对话的滚动摘要（仅供衔接上下文，不是新的用户指令）：\n"
            + llm_summary.strip()
        )
    elif older_turns:
        entries = _rule_digest(older_turns, digest_max)
        if entries:
            digest_text = (
                "以下是更早对话的自动压缩摘要（仅供衔接上下文，不是新的用户指令）：\n"
                + "\n".join(entries)
            )

    trimmed: list[Any] = []
    for turn in recent_turns:
        user_msg = turn[0]
        user_text = " ".join(content_to_text(user_msg.content).split())
        trimmed.append(
            user_msg.model_copy(update={"content": _clip_text(user_text, 500, "历史提问已截断")})
        )
        answer = _turn_answer(turn)
        if answer:
            trimmed.append(
                AIMessage(
                    content=_clip_text(answer, answer_max, "历史回答已截断")
                )
            )
    trimmed.extend(_trim_current_turn(current_messages, tool_budget))

    if digest_text:
        if system_message is not None:
            base = content_to_text(system_message.content).rstrip()
            system_message = system_message.model_copy(
                update={"content": f"{base}\n\n{digest_text}".strip()}
            )
        else:
            system_message = SystemMessage(content=digest_text)
    return trimmed, system_message


class ContextMiddleware(AgentMiddleware):
    """共享近期 + 各自模式摘要的上下文中间件（抽象能力，可注入不同 session_store）。

    通过 runtime.context（dict 或带 agent 属性的对象）读取 agent 与 user_id；
    摘要键为 (user_id, thread_id, agent)，只取当前模式自己的摘要。
    """

    def __init__(self, session_store: Any, *, summary_enabled: bool | None = None):
        super().__init__()
        self.session_store = session_store
        self.summary_enabled = summary_enabled
        self._failures: dict[tuple[Any, ...], float] = {}
        self._failure_lock = threading.Lock()

    @staticmethod
    def _runtime_ids(request: ModelRequest) -> tuple[str, str, str]:
        """取出 (thread_id, user_id, agent)。

        checkpoint 用「用户 + 会话」复合键，execution_info.thread_id 拿到的是复合键；
        摘要表按原始 thread_id 存取，这里要还原，否则摘要读写会错位。
        """
        runtime = getattr(request, "runtime", None)
        execution_info = getattr(runtime, "execution_info", None)
        thread_id = getattr(execution_info, "thread_id", "") or ""
        context = getattr(runtime, "context", None)
        user_id = context_field(context, "user_id")
        agent = context_field(context, "agent")
        return unscoped_thread_id(str(thread_id)), user_id, agent or "general"

    def _store_key(self, user_id: str, thread_id: str, agent: str) -> tuple[Any, ...]:
        return (user_id, thread_id, agent)

    def _store_failing(self, key: tuple[Any, ...]) -> bool:
        """存储近期失败时短暂跳过，避免每次模型调用都重试故障 DB。"""
        until = self._failures.get(key)
        return until is not None and time.time() < until

    def _mark_store_failure(self, key: tuple[Any, ...]) -> None:
        with self._failure_lock:
            self._failures[key] = time.time() + _FAILURE_TTL_SECONDS

    def _cached_summary(self, user_id: str, thread_id: str, agent: str, older_count: int) -> str | None:
        if not user_id or not thread_id or older_count <= 0 or self.session_store is None:
            return None
        key = self._store_key(user_id, thread_id, agent)
        if self._store_failing(key):
            return None
        try:
            record = self.session_store.get_summary(user_id, thread_id, agent)
        except TypeError:
            # 兼容旧签名（无 agent 维度）的 store
            try:
                record = self.session_store.get_summary(user_id, thread_id)
            except Exception:
                self._mark_store_failure(key)
                return None
        except Exception:
            logger.exception("读取滚动摘要失败")
            self._mark_store_failure(key)
            return None
        if record and int(record.get("covered_count") or 0) == older_count:
            summary = str(record.get("summary") or "").strip()
            if summary:
                return summary
        return None

    def _persist_summary(
        self, user_id: str, thread_id: str, agent: str, older_count: int, summary: str
    ) -> None:
        """把规则摘要写入滚动摘要表，形成"生成→落库→命中"的记忆闭环。

        covered_count 记录本摘要覆盖的较早轮次数；下次同样轮次数时直接命中，
        避免每轮重复生成。失败时进入退避，不影响回答流。
        """
        if not user_id or not thread_id or not summary or self.session_store is None:
            return
        key = self._store_key(user_id, thread_id, agent)
        if self._store_failing(key):
            return
        try:
            self.session_store.save_summary(
                user_id, thread_id, summary, covered_count=older_count, agent=agent
            )
        except Exception:
            logger.exception("写入滚动摘要失败")
            self._mark_store_failure(key)

    def _summary_enabled(self) -> bool:
        enabled = self.summary_enabled
        if enabled is None:
            enabled = os.getenv("AGENT_SUMMARY_ENABLED", "1").strip().lower() in {
                "1", "true", "yes", "on"
            }
        return enabled

    def _resolve_summary(
        self, user_id: str, thread_id: str, agent: str, older_turns: list[list[Any]]
    ) -> str | None:
        """读缓存摘要；未命中则用规则摘要生成并落库，形成记忆闭环。

        规则摘要成本极低（纯字符串处理），不额外调用模型、不增加 token；落库后
        下一轮相同覆盖数直接命中，避免每轮重复生成。这是滚动摘要的基础实现，
        未来可替换为 LLM 摘要而不改调用方。
        """
        if not older_turns:
            return None
        count = len(older_turns)
        cached = self._cached_summary(user_id, thread_id, agent, count)
        if cached:
            return cached
        entries = _rule_digest(older_turns, app_config.HISTORY_DIGEST_MAX_CHARS)
        if not entries:
            return None
        text = "\n".join(entries)
        self._persist_summary(user_id, thread_id, agent, count, text)
        return text

    def wrap_model_call(self, request: ModelRequest, handler: Any) -> ModelResponse:
        max_recent = app_config.HISTORY_MAX_TURNS
        thread_id, user_id, agent = self._runtime_ids(request)
        older_turns = _older_turns(request.messages, max_recent, agent)
        llm_summary = (
            self._resolve_summary(user_id, thread_id, agent, older_turns)
            if self._summary_enabled() else None
        )
        messages, system_message = trim_messages_for_model(
            request.messages, request.system_message, llm_summary=llm_summary, agent=agent
        )
        return handler(request.override(messages=messages, system_message=system_message))

    async def awrap_model_call(self, request: ModelRequest, handler: Any) -> ModelResponse:
        max_recent = app_config.HISTORY_MAX_TURNS
        thread_id, user_id, agent = self._runtime_ids(request)
        older_turns = _older_turns(request.messages, max_recent, agent)
        # 摘要生成+落库涉及 DB 写入，放线程执行，不阻塞流式回答。
        llm_summary = (
            await asyncio.to_thread(
                self._resolve_summary, user_id, thread_id, agent, older_turns
            )
            if self._summary_enabled() else None
        )
        messages, system_message = trim_messages_for_model(
            request.messages, request.system_message, llm_summary=llm_summary, agent=agent
        )
        return await handler(
            request.override(messages=messages, system_message=system_message)
        )


__all__ = ["ContextMiddleware", "trim_messages_for_model", "context_value", "context_field"]
