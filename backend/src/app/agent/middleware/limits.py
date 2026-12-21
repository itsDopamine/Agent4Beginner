"""调用限流中间件装配：防 agent 工具/模型循环失控。

预算集中在 app.core.config（默认工具 4 / 模型 6，AGENT_MAX_* 可覆盖），
上限为 0 表示显式关闭该项。所有模式无条件启用，不是模式可选装饰。
"""

from __future__ import annotations

from typing import Any

from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware

from app.core.config import MAX_MODEL_CALLS_PER_TURN, MAX_TOOL_CALLS_PER_TURN


def limit_middleware() -> list[Any]:
    """构造基础限流中间件列表（enabled 的预算才装配）。"""
    result: list[Any] = []
    if MAX_TOOL_CALLS_PER_TURN > 0:
        # exit_behavior=end：到工具上限直接终止，避免 continue 模式下模型在工具被
        # 屏蔽后仍空转多轮、每轮重发全量 prompt（token 浪费的主要来源之一）。
        result.append(
            ToolCallLimitMiddleware(
                tool_name=None, run_limit=MAX_TOOL_CALLS_PER_TURN, exit_behavior="end"
            )
        )
    if MAX_MODEL_CALLS_PER_TURN > 0:
        result.append(
            ModelCallLimitMiddleware(
                run_limit=MAX_MODEL_CALLS_PER_TURN, exit_behavior="end"
            )
        )
    return result


__all__ = ["limit_middleware"]
