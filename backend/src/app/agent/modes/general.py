"""通用问答模式：采用基础默认配置，无额外领域能力。

通用模式是"基础能力的默认实例"，可随基础工具/中间件演进自动受益，
不做智能路由（用户主动选择），符合用户决策。
"""

from dataclasses import replace

from app.agent.base import BASE_MODE_CONFIG, ModeConfig

GENERAL_CONFIG: ModeConfig = replace(
    BASE_MODE_CONFIG,
    key="general",
    title="通用助手",
    default_error="回答失败，请稍后再试。",
)

__all__ = ["GENERAL_CONFIG"]
