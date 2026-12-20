"""中间件能力：注册/合并抽象 + 基础/可选中间件工厂。

中间件顺序有 onion 语义（before 正序、after 逆序、wrap 首个最外层），
且 langchain 按 name 去重、同名会 AssertionError。merge_middleware 统一处理：
基础中间件在前、专用中间件追加在后，同名以专用覆盖，保证顺序确定。
"""

from __future__ import annotations

from typing import Any, Iterable

from langchain.agents.middleware import (
    AgentMiddleware,
    ModelCallLimitMiddleware,
    ModelRequest,
    ModelResponse,
    ToolCallLimitMiddleware,
)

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


class ExtraBodyMiddleware(AgentMiddleware):
    """把 runtime.context 里的 extra_body 逐请求注入模型参数。

    中间件事先不知道有哪些开关：编排层把请求级参数经 build_extra_body() 组装成
    context["extra_body"] 字典，本中间件只负责把它合并进 model_settings.extra_body。
    新增任何网关扩展参数（深度思考、thinking_budget 等）都无需改这里。

    LangChain 每次模型调用前用 model_settings 重新 bind 模型，因此同一 agent
    可逐请求切换参数，无需按开关重建或缓存多份模型。
    """

    @staticmethod
    def _context_extra_body(request: ModelRequest) -> dict[str, Any]:
        from shared.capabilities.context import context_value

        runtime = getattr(request, "runtime", None)
        value = context_value(getattr(runtime, "context", None), "extra_body")
        return dict(value) if isinstance(value, dict) else {}

    @classmethod
    def _settings(cls, request: ModelRequest) -> dict[str, Any]:
        injected = cls._context_extra_body(request)
        settings = dict(request.model_settings or {})
        if not injected:
            return settings
        body = dict(settings.get("extra_body") or {})
        body.update(injected)
        settings["extra_body"] = body
        return settings

    def wrap_model_call(self, request: ModelRequest, handler: Any) -> ModelResponse:
        return handler(request.override(model_settings=self._settings(request)))

    async def awrap_model_call(self, request: ModelRequest, handler: Any) -> ModelResponse:
        return await handler(request.override(model_settings=self._settings(request)))


def base_middleware() -> list[Any]:
    """基础中间件：所有模式无条件启用，不是模式可选装饰。

    包含四类 agent 运行基础设施：
    - 消息时间戳；
    - 请求级 extra_body 注入（深度思考等开关）；
    - 工具调用上限（防工具循环）；
    - 模型调用上限（防 agent 循环把 token 撑爆）。
    预算集中在 shared.config，默认开启；上限为 0 表示显式关闭该项。
    """
    from shared.config import MAX_MODEL_CALLS_PER_TURN, MAX_TOOL_CALLS_PER_TURN

    result: list[Any] = [MessageTimeMiddleware(), ExtraBodyMiddleware()]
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


__all__ = [
    "ExtraBodyMiddleware",
    "base_middleware",
    "merge_middleware",
]
