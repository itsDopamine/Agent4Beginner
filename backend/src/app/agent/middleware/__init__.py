"""中间件装配层：显式清单 = 所有模式无条件启用的基础中间件。

设计取舍（见方案 v2 §5.4）：显式清单而非装饰器自动注册——顺序确定、可审查。
新增基础中间件 = 加一个文件 + 在 base_middleware() 装配；模式专属中间件走
各自 config.extra_middleware。合并去重由 registry.merge_middleware 统一处理。
"""

from __future__ import annotations

from typing import Any

from app.agent.middleware.extra_body import ExtraBodyMiddleware
from app.agent.middleware.limits import limit_middleware
from app.agent.middleware.registry import merge_middleware
from app.core.session_store import MessageTimeMiddleware


def base_middleware() -> list[Any]:
    """基础中间件：所有模式无条件启用，不是模式可选装饰。

    包含四类 agent 运行基础设施：
    - 消息时间戳；
    - 请求级 extra_body 注入（深度思考等开关）；
    - 工具调用上限（防工具循环）；
    - 模型调用上限（防 agent 循环把 token 撑爆）。
    """
    return [MessageTimeMiddleware(), ExtraBodyMiddleware(), *limit_middleware()]


__all__ = ["base_middleware", "merge_middleware", "ExtraBodyMiddleware"]
