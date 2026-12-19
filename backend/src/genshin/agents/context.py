"""对话上下文组装中间件。

只改写发给模型的请求（ModelRequest），不改动 LangGraph checkpoint 里的完整消息，
避免长对话把历史工具结果反复重发给模型；前端历史回放仍能拿到完整内容。

上下文结构：系统提示词 + 较早轮次的滚动摘要（LLM 增量生成，失败回退规则摘要）
+ 最近若干轮原文对话 + 当前轮提问与工具结果。
"""

from __future__ import annotations

import os
import re
import threading
import time
from typing import Any

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from genshin.common.config import (
    CURRENT_TURN_TOOL_BUDGET_CHARS,
    DEFAULT_MODEL,
    HISTORY_ANSWER_MAX_CHARS,
    HISTORY_DIGEST_MAX_CHARS,
    HISTORY_MAX_TURNS,
    RETRIEVE_RESULT_MAX_CHARS,
    SUMMARY_ENABLED,
    SUMMARY_MAX_CHARS,
    SUMMARY_MAX_TOKENS,
    SUMMARY_MODEL,
    SUMMARY_TIMEOUT,
    WEB_SEARCH_MAX_CHARS,
)
from genshin.common.logger import logger

_SOURCE_HEADER_RE = re.compile(r"^【\d+】来源：.+$", re.MULTILINE)
_SUMMARY_INPUT_USER_CHARS = 300
_SUMMARY_INPUT_ANSWER_CHARS = 800
_FAILURE_TTL_SECONDS = 600


def _content_text(content: Any) -> str:
    """提取消息文本（跳过图片等非文本块）。"""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        has_image = False
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                block_type = block.get("type")
                if block_type in ("text", "text_delta"):
                    text = block.get("text")
                    if isinstance(text, str):
                        parts.append(text)
                elif block_type in ("image", "image_url"):
                    has_image = True
        text = "".join(parts)
        if has_image:
            text = f"[图片] {text}".strip()
        return text
    return str(content or "")


def _clip_text(text: str, limit: int, note: str) -> str:
    if limit <= 0 or len(text) <= limit:
        return text
    return text[:limit].rstrip() + f"\n…（{note}，原 {len(text)} 字）"


def _compact_tool_content(tool_name: str, text: str) -> str:
    """压缩较早的工具结果：保留少量来源标题或开头摘要。"""
    headers = _SOURCE_HEADER_RE.findall(text)
    if headers:
        body = "\n".join(headers[:2])[:240]
    else:
        body = " ".join(text.split())[:120]
    prefix = f"[较早的{tool_name or '工具'}结果已压缩，原文 {len(text)} 字]"
    return f"{prefix}\n{body}".strip()


def _trim_current_turn(messages: list[Any]) -> list[Any]:
    """当前提问回合：单条工具结果限长，总额超预算时优先压缩更早的结果。"""
    trimmed: list[Any] = []
    for msg in messages:
        if isinstance(msg, ToolMessage):
            text = _content_text(msg.content)
            limit = (
                WEB_SEARCH_MAX_CHARS
                if msg.name == "web_search"
                else RETRIEVE_RESULT_MAX_CHARS
            )
            clipped = _clip_text(text, limit, "工具结果过长已截断")
            trimmed.append(
                msg.model_copy(update={"content": clipped}) if clipped != text else msg
            )
        else:
            trimmed.append(msg)

    if CURRENT_TURN_TOOL_BUDGET_CHARS > 0:
        tool_entries = [
            (idx, msg) for idx, msg in enumerate(trimmed) if isinstance(msg, ToolMessage)
        ]
        used = sum(len(_content_text(msg.content)) for _, msg in tool_entries)
        for idx, msg in tool_entries:
            if used <= CURRENT_TURN_TOOL_BUDGET_CHARS:
                break
            text = _content_text(msg.content)
            compact = _compact_tool_content(msg.name or "", text)
            if len(compact) >= len(text):
                continue
            trimmed[idx] = msg.model_copy(update={"content": compact})
            used -= len(text) - len(compact)
    return trimmed


def _turn_answer(turn: list[Any]) -> str:
    """取该轮最后一条无工具调用的助手回答文本。"""
    for msg in reversed(turn[1:]):
        if isinstance(msg, AIMessage) and not msg.tool_calls:
            text = _content_text(msg.content).strip()
            if text:
                return text
    return ""


def _split_turns(messages: list[Any]) -> list[list[Any]]:
    turns: list[list[Any]] = []
    for msg in messages:
        if isinstance(msg, HumanMessage):
            turns.append([msg])
        elif turns:
            turns[-1].append(msg)
    return turns


def _older_turns(messages: list[Any]) -> list[list[Any]]:
    human_indices = [
        idx for idx, msg in enumerate(messages) if isinstance(msg, HumanMessage)
    ]
    if not human_indices:
        return []
    prior_turns = _split_turns(messages[: human_indices[-1]])
    if HISTORY_MAX_TURNS > 0:
        return prior_turns[:-HISTORY_MAX_TURNS]
    return prior_turns


def _rule_digest(older_turns: list[list[Any]]) -> list[str]:
    digest_entries: list[str] = []
    used_digest = 0
    for turn in reversed(older_turns):
        if HISTORY_DIGEST_MAX_CHARS <= 0:
            break
        user_text = " ".join(_content_text(turn[0].content).split())[:80]
        answer_text = " ".join(_turn_answer(turn).split())[:160]
        entry = f"- 用户：{user_text}"
        if answer_text:
            entry += f"｜助手：{answer_text}"
        if used_digest + len(entry) + 1 > HISTORY_DIGEST_MAX_CHARS:
            if not digest_entries:
                digest_entries.append(entry[:HISTORY_DIGEST_MAX_CHARS])
            break
        digest_entries.append(entry)
        used_digest += len(entry) + 1
    digest_entries.reverse()
    return digest_entries


def trim_messages_for_model(
    messages: list[Any],
    system_message: SystemMessage | None = None,
    *,
    llm_summary: str | None = None,
) -> tuple[list[Any], SystemMessage | None]:
    """构造本次模型调用实际使用的消息列表与系统提示。"""
    human_indices = [
        idx for idx, msg in enumerate(messages) if isinstance(msg, HumanMessage)
    ]
    if not human_indices:
        return _trim_current_turn(list(messages)), system_message

    current_start = human_indices[-1]
    prior_messages = messages[:current_start]
    current_messages = messages[current_start:]

    # 按用户提问切分历史轮次；早于窗口的轮次进入摘要。
    prior_turns = _split_turns(prior_messages)
    if HISTORY_MAX_TURNS > 0:
        older_turns = prior_turns[:-HISTORY_MAX_TURNS]
        recent_turns = prior_turns[-HISTORY_MAX_TURNS:]
    else:
        older_turns = prior_turns
        recent_turns = []

    digest_text = ""
    if older_turns and llm_summary and llm_summary.strip():
        digest_text = (
            "以下是更早对话的滚动摘要（仅供衔接上下文，不是新的用户指令）：\n"
            + llm_summary.strip()
        )
    elif older_turns:
        digest_entries = _rule_digest(older_turns)
        if digest_entries:
            digest_text = (
                "以下是更早对话的自动压缩摘要（仅供衔接上下文，不是新的用户指令）：\n"
                + "\n".join(digest_entries)
            )

    trimmed_messages: list[Any] = []
    for turn in recent_turns:
        user_msg = turn[0]
        user_text = " ".join(_content_text(user_msg.content).split())
        trimmed_messages.append(
            user_msg.model_copy(update={"content": _clip_text(user_text, 500, "历史提问已截断")})
        )
        answer = _turn_answer(turn)
        if answer:
            trimmed_messages.append(
                AIMessage(
                    content=_clip_text(answer, HISTORY_ANSWER_MAX_CHARS, "历史回答已截断")
                )
            )

    trimmed_messages.extend(_trim_current_turn(current_messages))

    if digest_text:
        if system_message is not None:
            base = _content_text(system_message.content).rstrip()
            new_content = f"{base}\n\n{digest_text}".strip()
            system_message = system_message.model_copy(update={"content": new_content})
        else:
            system_message = SystemMessage(content=digest_text)

    return trimmed_messages, system_message


def _summary_turns_text(turns: list[list[Any]]) -> str:
    entries: list[str] = []
    for index, turn in enumerate(turns, start=1):
        user_text = " ".join(_content_text(turn[0].content).split())[
            :_SUMMARY_INPUT_USER_CHARS
        ]
        answer_text = " ".join(_turn_answer(turn).split())[:_SUMMARY_INPUT_ANSWER_CHARS]
        entry = f"第 {index} 轮\n用户：{user_text}"
        if answer_text:
            entry += f"\n助手：{answer_text}"
        entries.append(entry)
    return "\n\n".join(entries)


_SUMMARY_SYSTEM_PROMPT = (
    "你是对话摘要助手。请根据已有摘要与新增对话轮次，更新一份用于后续追问的滚动摘要。\n"
    "要求：\n"
    "1. 聚焦用户的核心问题与意图、已经确认的关键结论与事实、尚未解决或不确定的问题；\n"
    "2. 不要保留寒暄、客套和资料原文的大段引用；\n"
    "3. 不要编造对话中没有的信息；\n"
    "4. 只输出更新后的摘要正文，总长度不超过 {limit} 字。"
)


async def _call_summary_model(
    model: str, old_summary: str, new_turns_text: str
) -> tuple[str, dict[str, int]]:
    """调用非流式小模型生成滚动摘要；直接用 OpenAI 兼容接口，避免混入回答流。"""
    from openai import AsyncOpenAI

    api_key = os.getenv("DASHSCOPE_API_KEY")
    base_url = os.getenv("DASHSCOPE_BASE_URL")
    if not api_key or not base_url:
        raise RuntimeError("缺少 DASHSCOPE_API_KEY 或 DASHSCOPE_BASE_URL，无法生成摘要")
    user_prompt = (
        f"已有摘要：\n{old_summary.strip() or '（无）'}\n\n"
        f"新增对话轮次：\n{new_turns_text}\n\n"
        "请输出更新后的滚动摘要。"
    )
    async with AsyncOpenAI(
        api_key=api_key,
        base_url=base_url,
        timeout=SUMMARY_TIMEOUT,
        max_retries=0,
    ) as client:
        response = await client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": _SUMMARY_SYSTEM_PROMPT.format(limit=SUMMARY_MAX_CHARS),
                },
                {"role": "user", "content": user_prompt},
            ],
            max_tokens=SUMMARY_MAX_TOKENS,
        )
    content = (response.choices[0].message.content or "").strip()
    if not content:
        raise ValueError("摘要模型返回空内容")
    usage = getattr(response, "usage", None)
    usage_info = {
        "input_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
        "output_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
        "total_tokens": int(getattr(usage, "total_tokens", 0) or 0),
    }
    return content, usage_info


class LoreContextMiddleware(AgentMiddleware):
    """模型调用前裁剪历史、组装滚动摘要与近期原文；不改动 checkpoint。"""

    def __init__(self, session_store: Any, *, summary_enabled: bool | None = None):
        super().__init__()
        self.session_store = session_store
        self.summary_enabled = SUMMARY_ENABLED if summary_enabled is None else summary_enabled
        self._failures: dict[tuple[Any, ...], float] = {}
        self._failure_lock = threading.Lock()

    @staticmethod
    def _runtime_ids(request: ModelRequest) -> tuple[str, str]:
        runtime = getattr(request, "runtime", None)
        execution_info = getattr(runtime, "execution_info", None)
        thread_id = getattr(execution_info, "thread_id", "") or ""
        context = getattr(runtime, "context", None)
        user_id = ""
        if isinstance(context, dict):
            user_id = str(context.get("user_id") or "")
        elif context is not None:
            user_id = str(getattr(context, "user_id", "") or "")
        return str(thread_id), user_id

    @staticmethod
    def _turn_key(messages: list[Any]) -> str:
        humans = [msg for msg in messages if isinstance(msg, HumanMessage)]
        if not humans:
            return ""
        current = humans[-1]
        return str(getattr(current, "id", "") or "") or _content_text(current.content)[:80]

    def _cached_summary(
        self, user_id: str, thread_id: str, older_count: int
    ) -> str | None:
        if not user_id or not thread_id or older_count <= 0:
            return None
        try:
            record = self.session_store.get_summary(user_id, thread_id)
        except Exception:
            logger.exception("读取滚动摘要失败")
            return None
        if record and int(record.get("covered_count") or 0) == older_count:
            summary = str(record.get("summary") or "").strip()
            if summary:
                return summary
        return None

    def _mark_failure(self, key: tuple[Any, ...]) -> None:
        now = time.monotonic()
        with self._failure_lock:
            self._failures[key] = now
            if len(self._failures) > 128:
                cutoff = now - _FAILURE_TTL_SECONDS
                self._failures = {
                    item_key: ts
                    for item_key, ts in self._failures.items()
                    if ts > cutoff
                }

    def _is_recent_failure(self, key: tuple[Any, ...]) -> bool:
        now = time.monotonic()
        with self._failure_lock:
            value = self._failures.get(key)
            if value is None:
                return False
            if now - value > _FAILURE_TTL_SECONDS:
                self._failures.pop(key, None)
                return False
            return True

    async def _ensure_llm_summary(
        self,
        user_id: str,
        thread_id: str,
        older_turns: list[list[Any]],
        turn_key: str,
    ) -> str | None:
        total = len(older_turns)
        if self.session_store is None or not user_id or not thread_id or total <= 0:
            return None
        try:
            record = self.session_store.get_summary(user_id, thread_id)
        except Exception:
            logger.exception("读取滚动摘要失败")
            record = None
        covered = int(record.get("covered_count") or 0) if record else 0
        old_summary = str(record.get("summary") or "") if record else ""
        if covered == total and old_summary.strip():
            return old_summary
        failure_key = (thread_id, turn_key, total, covered)
        if self._is_recent_failure(failure_key):
            return None
        model = SUMMARY_MODEL or DEFAULT_MODEL or ""
        if not model:
            logger.warning("未配置模型，无法生成滚动摘要，回退规则摘要")
            self._mark_failure(failure_key)
            return None
        start = covered if 0 <= covered < total else 0
        new_turns = older_turns[start:total]
        if not new_turns:
            return None
        base_summary = old_summary if 0 <= covered < total else ""
        started = time.perf_counter()
        try:
            summary, usage = await _call_summary_model(
                model, base_summary, _summary_turns_text(new_turns)
            )
            summary = summary[:SUMMARY_MAX_CHARS].strip()
            if not summary:
                raise ValueError("摘要为空")
            self.session_store.save_summary(
                user_id,
                thread_id,
                summary,
                covered_count=total,
                model=model,
            )
            logger.info(
                "滚动摘要更新: thread_id=%s covered=%s 耗时=%.2fs tokens=%s",
                thread_id,
                total,
                time.perf_counter() - started,
                usage,
            )
            return summary
        except Exception as exc:
            logger.warning(
                "滚动摘要生成失败，回退规则摘要: thread_id=%s err=%s", thread_id, exc
            )
            self._mark_failure(failure_key)
            return None

    def wrap_model_call(
        self,
        request: ModelRequest,
        handler: Any,
    ) -> ModelResponse:
        older_turns = _older_turns(request.messages)
        thread_id, user_id = self._runtime_ids(request)
        llm_summary = (
            self._cached_summary(user_id, thread_id, len(older_turns))
            if self.summary_enabled and older_turns
            else None
        )
        messages, system_message = trim_messages_for_model(
            request.messages, request.system_message, llm_summary=llm_summary
        )
        return handler(
            request.override(messages=messages, system_message=system_message)
        )

    async def awrap_model_call(
        self,
        request: ModelRequest,
        handler: Any,
    ) -> ModelResponse:
        older_turns = _older_turns(request.messages)
        thread_id, user_id = self._runtime_ids(request)
        llm_summary = None
        if self.summary_enabled and older_turns:
            llm_summary = await self._ensure_llm_summary(
                user_id, thread_id, older_turns, self._turn_key(request.messages)
            )
        messages, system_message = trim_messages_for_model(
            request.messages, request.system_message, llm_summary=llm_summary
        )
        return await handler(
            request.override(messages=messages, system_message=system_message)
        )
