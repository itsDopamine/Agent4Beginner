"""模型工厂实现：基于 OpenAI 兼容接口，保留第三方网关的 reasoning_content 思考字段。

可替换的工厂契约（ModelFactory）在 contracts.py；请求参数映射在 params.py。
具体模式可传入自己的 model_factory 替换默认实现（例如不同超时/重试/采样参数）。
"""

from __future__ import annotations

from typing import Any

from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatResult
from langchain_openai import ChatOpenAI

from app.agent.contracts import ModelFactory
from app.core.config import MODEL_API_KEY, MODEL_BASE_URL


def _reasoning_from_dict(payload: Any) -> str:
    if not isinstance(payload, dict):
        return ""
    for key in ("reasoning_content", "reasoning"):
        value = payload.get(key)
        if isinstance(value, str) and value:
            return value
    return ""


class ReasoningChatModel(ChatOpenAI):
    """兼容第三方网关的思考字段：把 reasoning_content 写回消息元数据。"""

    def _convert_chunk_to_generation_chunk(
        self, chunk: dict, default_chunk_class: type, base_generation_info: dict | None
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
            if reasoning and not generation_chunk.message.additional_kwargs.get(
                "reasoning_content"
            ):
                generation_chunk.message.additional_kwargs["reasoning_content"] = reasoning
        return generation_chunk

    def _create_chat_result(
        self, response: dict | Any, generation_info: dict | None = None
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
                lc_message.additional_kwargs["reasoning_content"] = reasoning
        return result


def simple_model_factory(model: str) -> Any:
    """简单模型工厂：OpenAI 兼容接口，不保留思考字段。需要思考字段时用 reasoning_model_factory。"""
    return init_chat_model(
        model=model,
        model_provider="openai",
        base_url=MODEL_BASE_URL,
        api_key=MODEL_API_KEY,
    )


def reasoning_model_factory(**extra_kwargs: Any) -> ModelFactory:
    """构造一个保留思考字段的模型工厂，可附加超时/重试/采样参数。

    返回闭包而非直接实例，便于作为 ModeConfig.model_factory 注入。
    请求级开关不走工厂：由 ExtraBodyMiddleware 逐请求动态注入，避免重建模型。
    """
    base: dict[str, Any] = {
        "model": "",
        "base_url": MODEL_BASE_URL,
        "api_key": MODEL_API_KEY,
        "stream_usage": True,
    }
    base.update(extra_kwargs)

    def factory(model: str) -> Any:
        kwargs = dict(base)
        kwargs["model"] = model
        # 去掉空值，避免把 None 传给 pydantic 校验
        kwargs = {k: v for k, v in kwargs.items() if v is not None}
        return ReasoningChatModel(**kwargs)

    return factory


__all__ = [
    "ReasoningChatModel",
    "reasoning_model_factory",
    "simple_model_factory",
]
