"""运行预算测试：循环控制/上下文/记忆是所有模式无条件启用的基础能力。"""

from __future__ import annotations

import unittest

from modes.base import BASE_MODE_CONFIG, ModeConfig, BaseMode
from shared import config as app_config
from shared.capabilities.context import ContextMiddleware
from shared.capabilities.middleware import base_middleware
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware


class _RuntimeStub:
    session_store = object()


def _mode(config: ModeConfig) -> BaseMode:
    return BaseMode(config, _RuntimeStub())


def _names(middlewares: list) -> set[str]:
    return {
        getattr(item, "name", None) or type(item).__name__
        for item in middlewares
    }


class RuntimeBudgetTests(unittest.TestCase):
    def test_default_budgets_are_enabled(self):
        # 默认必须非 0：历史教训是默认 0 导致通用模式工具循环 16 次、输入 token 爆炸。
        self.assertGreater(app_config.MAX_TOOL_CALLS_PER_TURN, 0)
        self.assertGreater(app_config.MAX_MODEL_CALLS_PER_TURN, 0)

    def test_base_middleware_always_has_limits(self):
        names = _names(base_middleware())
        self.assertIn(ToolCallLimitMiddleware.__name__, names)
        self.assertIn(ModelCallLimitMiddleware.__name__, names)

    def test_all_modes_get_limits_and_context(self):
        # 通用/私厨/考据都必须拿到循环控制 + 上下文/记忆中间件，不能靠模式开关。
        configs = [
            BASE_MODE_CONFIG,
            ModeConfig(key="chef", title="私厨"),
            ModeConfig(key="genshin", title="考据"),
        ]
        for config in configs:
            with self.subTest(mode=config.key):
                names = _names(_mode(config).build_middleware())
                self.assertIn(ToolCallLimitMiddleware.__name__, names)
                self.assertIn(ModelCallLimitMiddleware.__name__, names)
                self.assertIn(ContextMiddleware.__name__, names)

    def test_limits_are_not_duplicated_and_end_on_tool_limit(self):
        # 直接数原始中间件列表（不是 set），确认每种限流只挂一个；且工具限流用 end
        # 收口，避免 continue 模式下模型在工具被屏蔽后空转多轮、重发全量 prompt。
        middleware = _mode(BASE_MODE_CONFIG).build_middleware()
        tool_limits = [m for m in middleware if isinstance(m, ToolCallLimitMiddleware)]
        model_limits = [m for m in middleware if isinstance(m, ModelCallLimitMiddleware)]
        self.assertEqual(len(tool_limits), 1)
        self.assertEqual(len(model_limits), 1)
        self.assertEqual(tool_limits[0].exit_behavior, "end")
        self.assertEqual(model_limits[0].exit_behavior, "end")


if __name__ == "__main__":
    unittest.main()
