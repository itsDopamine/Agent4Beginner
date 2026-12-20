"""模型工厂能力：可替换的"如何构造聊天模型"抽象。

默认实现基于 OpenAI 兼容接口，并保留第三方网关的 reasoning_content 思考字段。
具体模式可传入自己的 model_factory 替换默认实现（例如需要不同超时/重试/采样参数）。
"""

from __future__ import annotations

from typing import Any, Callable

from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatResult
from langchain_openai import ChatOpenAI

from shared.config import MODEL_API_KEY, MODEL_BASE_URL

# 模型工厂签名：(model 名) -> 聊天模型实例
# 请求级开关不进工厂：由 ExtraBodyMiddleware 在每次调用时经 model_settings 动态注入，
# 同一个 agent 可逐请求切换，无需按开关重建/缓存多份模型。
ModelFactory = Callable[[str], Any]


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


def build_extra_body(**params: Any) -> dict[str, Any]:
    """通用工具：把扩展参数组装成 extra_body 字典，值为 None 的字段自动省略。

    不绑定任何模型供应商；具体参数名由调用方决定（见 map_request_params）。
    用 **params 收集，新增参数时多传一个关键字即可，本函数与中间件都无需改动。
    """
    return {key: value for key, value in params.items() if value is not None}


# ---- 供应商适配层：更换模型网关时只需修改本段 ----
def map_request_params(enable_thinking: bool | None = None) -> dict[str, Any]:
    """把应用层请求参数映射为当前网关的扩展字段。

    enable_thinking 是本项目对前端暴露的开关（应用层语义，与网关无关）。
    当前网关在 OpenAI 兼容模式下用同名扩展字段表达；若换成其他网关
    （例如 thinking={"type": ...} 或 reasoning_effort），只改本函数即可，
    编排层、中间件、前端都无需改动。

    None 表示"不干预"：不写入该字段，让模型沿用自身默认行为。
    """
    return build_extra_body(enable_thinking=enable_thinking)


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
    "ModelFactory",
    "ReasoningChatModel",
    "build_extra_body",
    "map_request_params",
    "reasoning_model_factory",
    "simple_model_factory",
]
