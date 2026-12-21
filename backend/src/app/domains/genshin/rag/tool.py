"""考据领域工具：retrieve_lore（领域专属，不进通用工具层）。

工具实现归入领域资产，模式（app/agent/modes/genshin.py）只引用它——这是"基建与业务隔离"
的目录级固化：通用工具层 agent/tools/ 只放 web_search 这类无业务依赖的工具。
工具结果自描述 status/summary/sources，基类只做通用透传。
"""

from __future__ import annotations

import asyncio
from typing import Any

from langchain_core.tools import tool

from app.core import config as app_config
from app.core.text import clip_tool_output
from app.domains.genshin.rag.retriever import retrieve_context


@tool(
    "retrieve_lore",
    description=(
        "从提瓦特/至冬资料库检索考据资料（PDF 正文、表格图、人物关系图）。"
        "回答世界观问题前必须先调用；检索词请提炼为具体人物、事件、地名等关键实体。"
    ),
    response_format="content_and_artifact",
)
async def retrieve_lore(query: str) -> tuple[str, dict[str, Any]]:
    """调用领域 RAG 检索，返回正文与自描述来源。"""
    text, sources = await asyncio.to_thread(retrieve_context, query)
    if text.startswith("知识库暂不可用"):
        summary, status = "资料库暂不可用", "error"
    elif not text or text.startswith("知识库中没有相关内容"):
        summary, status = "未命中相关资料", "done"
    else:
        summary, status = f"命中 {len(sources)} 条资料", "done"
    return (
        clip_tool_output(text, app_config.TOOL_RESULT_MAX_CHARS),
        {"sources": sources, "status": status, "summary": summary},
    )


__all__ = ["retrieve_lore"]
