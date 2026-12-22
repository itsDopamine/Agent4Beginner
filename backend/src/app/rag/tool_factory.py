"""RAG 工具工厂：把任意 RagProfile 绑定为领域检索工具。

工具实例应由领域层创建并放入对应 ModeConfig.tools，不放进 BUILTIN_TOOLS，
避免某个知识库被无关模式默认挂载。
"""

from __future__ import annotations

import asyncio
from typing import Any

from langchain_core.tools import tool
from langchain_core.tools.base import BaseTool

from app.core import config as app_config
from app.core.text import clip_tool_output
from app.rag.config import RagProfile, get_profile
from app.rag.retriever import retrieve_context


def build_retrieve_tool(
    rag_id: str,
    name: str,
    description: str,
    *,
    profile: RagProfile | None = None,
) -> BaseTool:
    """基于知识库实例生成结构化检索工具；工具名与提示词由领域层决定。"""
    p = profile or get_profile(rag_id)
    if p.rag_id != rag_id:
        raise ValueError(f"profile 与 rag_id 不一致：{p.rag_id} != {rag_id}")

    async def _retrieve(query: str) -> tuple[str, dict[str, Any]]:
        text, sources = await asyncio.to_thread(retrieve_context, query, profile=p)
        if text.startswith("知识库暂不可用"):
            summary, status = "资料库暂不可用", "error"
        elif not text or text.startswith("知识库中没有相关内容"):
            summary, status = "未命中相关资料", "done"
        else:
            summary, status = f"命中 {len(sources)} 条资料", "done"
        return (
            clip_tool_output(text, app_config.TOOL_RESULT_MAX_CHARS),
            {"sources": sources, "status": status, "summary": summary, "rag_id": p.rag_id},
        )

    return tool(
        name,
        description=description,
        response_format="content_and_artifact",
    )(_retrieve)  # type: ignore[return-value]


__all__ = ["build_retrieve_tool"]
