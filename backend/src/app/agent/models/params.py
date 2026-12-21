"""供应商适配层：请求参数 → 网关扩展字段的唯一映射点。

换模型网关只改本文件 map_request_params（见方案 v2 §6.6）——编排、中间件、
前端都不动。ModelFactory 契约也从这里导出（实现在 factories.py）。
"""

from __future__ import annotations

from typing import Any

from app.agent.contracts import ModelFactory


def build_extra_body(**params: Any) -> dict[str, Any]:
    """通用工具：把扩展参数组装成 extra_body 字典，值为 None 的字段自动省略。

    不绑定任何模型供应商；具体参数名由调用方决定（见 map_request_params）。
    用 **params 收集，新增参数时多传一个关键字即可，本函数与中间件都无需改动。
    """
    return {key: value for key, value in params.items() if value is not None}


def map_request_params(enable_thinking: bool | None = None) -> dict[str, Any]:
    """把应用层请求参数映射为当前网关的扩展字段。

    enable_thinking 是本项目对前端暴露的开关（应用层语义，与网关无关）。
    当前网关在 OpenAI 兼容模式下用同名扩展字段表达；若换成其他网关
    （例如 thinking={"type": ...} 或 reasoning_effort），只改本函数即可。
    None 表示"不干预"：不写入该字段，让模型沿用自身默认行为。
    """
    return build_extra_body(enable_thinking=enable_thinking)


__all__ = ["ModelFactory", "build_extra_body", "map_request_params"]
