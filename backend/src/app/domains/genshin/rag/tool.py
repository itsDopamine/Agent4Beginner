"""考据领域工具：retrieve_lore（领域专属，不进通用工具层）。

工具实现由 RAG 基础能力 app/rag/tool_factory.py 提供，领域层只声明
rag_id、工具名与提示词，再交给模式（app/agent/modes/genshin.py）绑定。
"""

from __future__ import annotations

from app.rag.tool_factory import build_retrieve_tool

retrieve_lore = build_retrieve_tool(
    "genshin",
    "retrieve_lore",
    description=(
        "从提瓦特/至冬资料库检索考据资料（PDF 正文、表格图、人物关系图）。"
        "回答世界观问题前必须先调用；检索词请提炼为具体人物、事件、地名等关键实体。"
    ),
)

__all__ = ["retrieve_lore"]
