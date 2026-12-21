"""请求级参数注入中间件：把 runtime.context 的 extra_body 逐请求注入模型。

中间件事先不知道有哪些开关：编排层把请求级参数经 map_request_params() 组装成
context["extra_body"] 字典，本中间件只负责把它合并进 model_settings.extra_body。
新增任何网关扩展参数（深度思考、thinking_budget 等）都无需改这里。

LangChain 每次模型调用前用 model_settings 重新 bind 模型，因此同一 agent
可逐请求切换参数，无需按开关重建或缓存多份模型。
"""

from __future__ import annotations

from typing import Any

from langchain.agents.middleware import (
    AgentMiddleware,
    ModelRequest,
    ModelResponse,
)


class ExtraBodyMiddleware(AgentMiddleware):
    """把 runtime.context 里的 extra_body 逐请求注入模型参数。"""

    @staticmethod
    def _context_extra_body(request: ModelRequest) -> dict[str, Any]:
        from app.agent.middleware.context import context_value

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


__all__ = ["ExtraBodyMiddleware"]
