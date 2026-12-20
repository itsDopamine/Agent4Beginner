"""上下文组装能力：共享近期原文 + 只注入当前模式摘要。

核心语义（用户已确认）：
- 近 N 轮对话原文对所有模式共享（模型能看到刚才另一个模式说了什么）；
- 更早历史按 (thread_id, agent) 各自摘要，切到某模式时**只注入当前模式的摘要**，
  其他模式的更早内容不进上下文（干净、省 token）。

只改写发给模型的 ModelRequest，不改 LangGraph checkpoint，前端历史回放仍拿完整内容。
模式身份从 ModelRequest.runtime.context 的 agent 字段读取（由编排层注入）。
"""

from __future__ import annotations

import os
import re
import threading
import time
from typing import Any

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from shared.common_logger import logger
from shared.text import content_to_text

# 来源标注行：匹配形如「[3] 来源：文件名（p.12）」或旧格式「【3】来源：文件名 p.12」，
# 用于压缩历史工具结果时保留引用行。只约定"方括号序号 + 来源字样"这一通用结构，
# 不绑定具体工具或模式；[n] 与来源 ref 是同一编号体系（见 citations.py）。
_SOURCE_HEADER_RE = re.compile(r"^(?:【\d+】|\[\d+\])\s*来源[:：].+$", re.MULTILINE)
_FAILURE_TTL_SECONDS = 600


def _env_int(*names: str, default: int) -> int:
    """按给定的多个键名依次查找，取第一个显式设置的值；都没设置用默认值。"""
    for name in names:
        raw = os.getenv(name)
        if raw is not None and raw.strip():
            return max(0, int(raw))
    return max(0, default)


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


def _trim_current_turn(messages: list[Any], tool_budget: int) -> list[Any]:
    trimmed: list[Any] = []
    for msg in messages:
        if isinstance(msg, ToolMessage):
            text = content_to_text(msg.content)
            # 通用键名优先，兼容旧 GENSHIN_* 配置；工具名仅用于选默认预算，不绑定模式。
            if msg.name == "web_search":
                limit = _env_int(
                    "AGENT_WEB_SEARCH_MAX_CHARS", "GENSHIN_WEB_SEARCH_MAX_CHARS", default=2000
                )
            else:
                limit = _env_int(
                    "AGENT_TOOL_RESULT_MAX_CHARS", "GENSHIN_RETRIEVE_RESULT_MAX_CHARS", default=5000
                )
            clipped = _clip_text(text, limit, "工具结果过长已截断")
            trimmed.append(
                msg.model_copy(update={"content": clipped}) if clipped != text else msg
            )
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
    max_recent = _env_int("AGENT_HISTORY_MAX_TURNS", default=4)
    answer_max = _env_int("AGENT_HISTORY_ANSWER_MAX_CHARS", default=1200)
    digest_max = _env_int("AGENT_HISTORY_DIGEST_MAX_CHARS", default=1000)
    tool_budget = _env_int("AGENT_CURRENT_TURN_TOOL_BUDGET_CHARS", default=10000)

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
        runtime = getattr(request, "runtime", None)
        execution_info = getattr(runtime, "execution_info", None)
        thread_id = getattr(execution_info, "thread_id", "") or ""
        context = getattr(runtime, "context", None)
        user_id = ""
        agent = ""
        if isinstance(context, dict):
            user_id = str(context.get("user_id") or "")
            agent = str(context.get("agent") or "")
        elif context is not None:
            user_id = str(getattr(context, "user_id", "") or "")
            agent = str(getattr(context, "agent", "") or "")
        return str(thread_id), user_id, agent or "general"

    def _cached_summary(self, user_id: str, thread_id: str, agent: str, older_count: int) -> str | None:
        if not user_id or not thread_id or older_count <= 0 or self.session_store is None:
            return None
        try:
            record = self.session_store.get_summary(user_id, thread_id, agent)
        except TypeError:
            # 兼容旧签名（无 agent 维度）的 store
            try:
                record = self.session_store.get_summary(user_id, thread_id)
            except Exception:
                return None
        except Exception:
            logger.exception("读取滚动摘要失败")
            return None
        if record and int(record.get("covered_count") or 0) == older_count:
            summary = str(record.get("summary") or "").strip()
            if summary:
                return summary
        return None

    def wrap_model_call(self, request: ModelRequest, handler: Any) -> ModelResponse:
        max_recent = _env_int("AGENT_HISTORY_MAX_TURNS", default=4)
        thread_id, user_id, agent = self._runtime_ids(request)
        older_turns = _older_turns(request.messages, max_recent, agent)
        enabled = self.summary_enabled
        if enabled is None:
            enabled = os.getenv("AGENT_SUMMARY_ENABLED", "1").strip().lower() in {
                "1", "true", "yes", "on"
            }
        llm_summary = (
            self._cached_summary(user_id, thread_id, agent, len(older_turns))
            if enabled and older_turns else None
        )
        messages, system_message = trim_messages_for_model(
            request.messages, request.system_message, llm_summary=llm_summary, agent=agent
        )
        return handler(request.override(messages=messages, system_message=system_message))

    async def awrap_model_call(self, request: ModelRequest, handler: Any) -> ModelResponse:
        # 异步路径暂与同步一致：摘要写入由独立后台任务/未来迭代补充，
        # 当前使用规则摘要兜底，避免阻塞回答流（见 idoc/Agent能力分层设计.md 已知限制）。
        max_recent = _env_int("AGENT_HISTORY_MAX_TURNS", default=4)
        thread_id, user_id, agent = self._runtime_ids(request)
        older_turns = _older_turns(request.messages, max_recent, agent)
        enabled = self.summary_enabled
        if enabled is None:
            enabled = os.getenv("AGENT_SUMMARY_ENABLED", "1").strip().lower() in {
                "1", "true", "yes", "on"
            }
        llm_summary = (
            self._cached_summary(user_id, thread_id, agent, len(older_turns))
            if enabled and older_turns else None
        )
        messages, system_message = trim_messages_for_model(
            request.messages, request.system_message, llm_summary=llm_summary, agent=agent
        )
        return await handler(
            request.override(messages=messages, system_message=system_message)
        )


__all__ = ["ContextMiddleware", "trim_messages_for_model"]
