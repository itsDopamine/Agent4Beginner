"""中间件能力：注册/合并抽象 + 基础/可选中间件工厂。

中间件顺序有 onion 语义（before 正序、after 逆序、wrap 首个最外层），
且 langchain 按 name 去重、同名会 AssertionError。merge_middleware 统一处理：
基础中间件在前、专用中间件追加在后，同名以专用覆盖，保证顺序确定。
"""

from __future__ import annotations

import os
from typing import Any, Iterable

from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware

from shared.session_store import MessageTimeMiddleware


def _middleware_name(item: Any) -> str:
    """取中间件名称：优先 name 属性，其次类名。"""
    name = getattr(item, "name", None)
    if isinstance(name, str) and name:
        return name
    return type(item).__name__


def merge_middleware(*groups: Iterable[Any]) -> list[Any]:
    """按 name 去重合并中间件，保持基础在前、专用在后；同名后者覆盖前者。

    create_agent 对同名中间件会抛 AssertionError，这里以 dict 保序去重。
    """
    merged: dict[str, Any] = {}
    for group in groups:
        for item in group or []:
            merged[_middleware_name(item)] = item
    return list(merged.values())


def base_middleware() -> list[Any]:
    """基础中间件：所有模式默认启用（消息时间戳）。"""
    return [MessageTimeMiddleware()]


def optional_limit_middleware() -> list[Any]:
    """可选调用上限中间件：按环境开关追加，控制成本与防止死循环。"""
    result: list[Any] = []
    tool_limit = int(os.getenv("AGENT_MAX_TOOL_CALLS_PER_TURN", "0"))
    model_limit = int(os.getenv("AGENT_MAX_MODEL_CALLS_PER_TURN", "0"))
    if tool_limit > 0:
        result.append(
            ToolCallLimitMiddleware(
                tool_name=None, run_limit=tool_limit, exit_behavior="continue"
            )
        )
    if model_limit > 0:
        result.append(
            ModelCallLimitMiddleware(
                run_limit=model_limit, exit_behavior="end"
            )
        )
    return result


__all__ = ["base_middleware", "merge_middleware", "optional_limit_middleware"]
