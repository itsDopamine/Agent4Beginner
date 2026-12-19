"""百炼 OpenAI 兼容接入层：保留思考模型返回的 reasoning_content。

langchain-openai 的 ChatOpenAI 只按 OpenAI 官方规范解析字段，会丢弃第三方网关
返回的 reasoning_content / reasoning。这里用子类把原始分片或响应里的思考文本
写回 AIMessage.additional_kwargs，供流式事件与会话历史使用。
"""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatResult
from langchain_openai import ChatOpenAI


def _reasoning_from_dict(payload: Any) -> str:
    if not isinstance(payload, dict):
        return ""
    for key in ("reasoning_content", "reasoning"):
        value = payload.get(key)
        if isinstance(value, str) and value:
            return value
    return ""


class ChatDashScope(ChatOpenAI):
    """兼容百炼等第三方网关的思考字段。"""

    def _convert_chunk_to_generation_chunk(
        self,
        chunk: dict,
        default_chunk_class: type,
        base_generation_info: dict | None,
    ):
        generation_chunk = super()._convert_chunk_to_generation_chunk(
            chunk, default_chunk_class, base_generation_info
        )
        if generation_chunk is None or not isinstance(
            generation_chunk.message, AIMessageChunk
        ):
            return generation_chunk
        if isinstance(chunk, dict):
            choices = chunk.get("choices") or []
            delta = choices[0].get("delta") if choices else None
            reasoning = _reasoning_from_dict(delta)
            if reasoning:
                current = generation_chunk.message.additional_kwargs.get(
                    "reasoning_content"
                )
                if not current:
                    generation_chunk.message.additional_kwargs["reasoning_content"] = (
                        reasoning
                    )
        return generation_chunk

    def _create_chat_result(
        self,
        response: dict | Any,
        generation_info: dict | None = None,
    ) -> ChatResult:
        result = super()._create_chat_result(response, generation_info)
        if isinstance(response, dict):
            raw = response
        else:
            dump = getattr(response, "model_dump", None)
            raw = dump() if callable(dump) else {}
        choices = raw.get("choices") or []
        message = choices[0].get("message") if choices else None
        reasoning = _reasoning_from_dict(message)
        if reasoning and result.generations:
            lc_message = result.generations[0].message
            if isinstance(lc_message, AIMessage):
                current = lc_message.additional_kwargs.get("reasoning_content")
                if current != reasoning:
                    lc_message.additional_kwargs["reasoning_content"] = reasoning
        return result
