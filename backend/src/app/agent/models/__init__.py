"""模型装配层：工厂实现 + 供应商参数适配的统一出口。

- factories.py：ReasoningChatModel / reasoning_model_factory / simple_model_factory
- params.py：map_request_params / build_extra_body（换网关只改这里）
- 契约 ModelFactory 定义在 agent/contracts.py
"""

from app.agent.contracts import ModelFactory
from app.agent.models.factories import (
    ReasoningChatModel,
    reasoning_model_factory,
    simple_model_factory,
)
from app.agent.models.params import build_extra_body, map_request_params

__all__ = [
    "ModelFactory",
    "ReasoningChatModel",
    "reasoning_model_factory",
    "simple_model_factory",
    "build_extra_body",
    "map_request_params",
]
