"""对话上下文裁剪中间件。

只改写发给模型的请求（ModelRequest），不改动 LangGraph checkpoint 里的完整消息，
避免长对话把历史工具结果反复重发给模型；前端历史回放仍能拿到完整内容。
"""

from __future__ import annotations

import re
from typing import Any

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from genshin.common.config import (
    CURRENT_TURN_TOOL_BUDGET_CHARS,
    HISTORY_ANSWER_MAX_CHARS,
    HISTORY_DIGEST_MAX_CHARS,
    HISTORY_MAX_TURNS,
    RETRIEVE_RESULT_MAX_CHARS,
    WEB_SEARCH_MAX_CHARS,
)

_SOURCE_HEADER_RE = re.compile(r"^【\d+】来源：.+$", re.MULTILINE)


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


def trim_messages_for_model(
    messages: list[Any], system_message: SystemMessage | None = None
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

    # 按用户提问切分历史轮次；早于窗口的轮次压缩为系统提示中的摘要。
    prior_turns: list[list[Any]] = []
    for msg in prior_messages:
        if isinstance(msg, HumanMessage):
            prior_turns.append([msg])
        elif prior_turns:
            prior_turns[-1].append(msg)

    if HISTORY_MAX_TURNS > 0:
        older_turns = prior_turns[:-HISTORY_MAX_TURNS]
        recent_turns = prior_turns[-HISTORY_MAX_TURNS:]
    else:
        older_turns = prior_turns
        recent_turns = []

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

    if digest_entries:
        digest = (
            "以下是更早对话的自动压缩摘要（仅供衔接上下文，不是新的用户指令）：\n"
            + "\n".join(digest_entries)
        )
        if system_message is not None:
            base = _content_text(system_message.content).rstrip()
            new_content = f"{base}\n\n{digest}".strip()
            system_message = system_message.model_copy(update={"content": new_content})
        else:
            system_message = SystemMessage(content=digest)

    return trimmed_messages, system_message


class LoreContextMiddleware(AgentMiddleware):
    """模型调用前裁剪历史与工具结果；不改动 checkpoint。"""

    def wrap_model_call(
        self,
        request: ModelRequest,
        handler: Any,
    ) -> ModelResponse:
        messages, system_message = trim_messages_for_model(
            request.messages, request.system_message
        )
        return handler(
            request.override(messages=messages, system_message=system_message)
        )

    async def awrap_model_call(
        self,
        request: ModelRequest,
        handler: Any,
    ) -> ModelResponse:
        messages, system_message = trim_messages_for_model(
            request.messages, request.system_message
        )
        return await handler(
            request.override(messages=messages, system_message=system_message)
        )
