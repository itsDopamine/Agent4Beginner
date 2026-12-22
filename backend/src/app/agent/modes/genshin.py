"""考据模式：覆盖人设 + RAG 工具 + 思考字段模型 + 上下文裁剪 + 结构化 SSE 事件。

领域 heavy 资产（RAG 工具 retrieve_lore、来源标注）在 app/domains/genshin/，
思考字段兼容与上下文裁剪在 app/agent/，此处只做编排与事件翻译，不重写检索/模型逻辑。
模式 = 基础能力 + 声明式差异：本文件不含工具实现，只引用领域工具（见方案 v2 §4.4）。
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from dataclasses import replace
from typing import Any

from app.agent.base import STREAM_EVENTS, BaseMode, ModeConfig, StreamState
from app.agent.models import map_request_params, reasoning_model_factory
from app.agent.state import ChatContext
from app.core.errors import is_timeout
from app.core.logging import logger
from app.core.schemas import ChatRequest
from app.domains.genshin.config import (
    MODEL_MAX_RETRIES,
    MODEL_MAX_TOKENS,
    MODEL_TEMPERATURE,
    MODEL_TIMEOUT,
)
from app.domains.genshin.rag.tool import retrieve_lore


def _make_genshin_model_factory() -> Any:
    kwargs: dict[str, Any] = {
        "stream_usage": True,
        "timeout": MODEL_TIMEOUT,
        "max_retries": MODEL_MAX_RETRIES,
    }
    if MODEL_TEMPERATURE is not None:
        kwargs["temperature"] = MODEL_TEMPERATURE
    if MODEL_MAX_TOKENS is not None:
        kwargs["max_tokens"] = MODEL_MAX_TOKENS
    return reasoning_model_factory(**kwargs)


GENSHIN_CONFIG: ModeConfig = replace(
    ModeConfig(key="genshin", title="提瓦特考据助手"),
    key="genshin",
    title="提瓦特考据助手",
    tools=(retrieve_lore,),
    model_factory=_make_genshin_model_factory(),
    stream_kind=STREAM_EVENTS,
    context_schema=ChatContext,
    default_error="考据失败，请稍后再试。",
)


class GenshinMode(BaseMode):
    """考据模式：覆写 stream 实现完整结构化事件，复用基类 agent/消息/迭代辅助。"""

    def build_context(
        self, user_id: str, agent: str | None = None, enable_thinking: bool | None = None
    ) -> Any:
        return ChatContext(
            user_id=user_id,
            agent=agent or self.config.key,
            extra_body=map_request_params(enable_thinking=enable_thinking),
        )

    async def stream(self, request: ChatRequest, user_id: str) -> AsyncIterator[tuple[str, Any]]:
        """考据专属编排（regen 重置、取消清理、超时），事件翻译复用基类 translate_chunk。"""
        started_at = time.perf_counter()
        agent = None
        state = StreamState()
        try:
            agent = await self.get_agent(request.model)
            thread_config = self.build_config(user_id, request.thread_id)
            if request.regenerate:
                await self._reset_tail(agent, thread_config)
                messages: list[Any] = []
            else:
                prompt = (request.message or "").strip()
                if not prompt:
                    yield ("error", {"message": "消息不能为空"})
                    return
                messages = self.build_messages(prompt, None, agent="genshin")
            context = self.build_context(user_id, enable_thinking=request.enable_thinking)
            async for mode, data in self.invoke(agent, messages, thread_config, context):
                for event, payload in self.translate_chunk(mode, data, state):
                    yield (event, payload)
            # 收尾兜底与基类一致：模型未按 finish_reason 正常收尾时补发正文/思考。
            for event, payload in self.settle_pending(state):
                yield (event, payload)
            answer_text = "".join(state.answer_parts).strip()
            if answer_text:
                await asyncio.to_thread(self.runtime.session_store.record_answer, user_id, request.thread_id, answer_text, None, "genshin")
            logger.info("考据回答完成: thread=%s 工具=%s 耗时=%.2fs", request.thread_id, state.call_seq, time.perf_counter() - started_at)
            yield ("done", {"thread_id": request.thread_id, "model": state.model})
        except asyncio.CancelledError:
            if agent is not None:
                await self._cleanup_after_cancel(agent, self.build_config(user_id, request.thread_id))
            raise
        except Exception as exc:
            # httpx.ReadTimeout / openai.APITimeoutError 都不是内置 TimeoutError
            # 的子类，必须用统一判定，否则这个分支永远不触发。
            if is_timeout(exc):
                logger.warning("考据模型响应超时: %s", exc)
                yield ("error", {"message": "模型响应超时，请稍后重试。"})
                return
            logger.exception("考据回答失败")
            yield ("error", {"message": self.friendly_error(exc)})



__all__ = ["GENSHIN_CONFIG", "GenshinMode"]
