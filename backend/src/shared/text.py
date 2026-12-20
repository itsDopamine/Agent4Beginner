"""消息文本归一工具：统一分散在 session_store / genshin_lore / context 的近似实现。

供各能力模式与共享模块复用，避免同一段"提取正文"逻辑多处维护。
"""

from __future__ import annotations

from typing import Any


def content_to_text(content: Any, *, join_sep: str = " ", image_placeholder: str = "") -> str:
    """从字符串或多模态内容块中提取正文。

    - 字符串：原样返回；
    - 列表：拼接 text / text_delta 块，图片块用 image_placeholder 占位（默认忽略）；
    - 其它：转字符串。

    join_sep 控制文本块之间的连接符：会话索引用空格，流式正文用空串。
    """
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        has_image = False
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                block_type = block.get("type")
                if block_type in ("text", "text_delta"):
                    text = block.get("text")
                    if isinstance(text, str):
                        parts.append(text)
                elif block_type in ("image", "image_url"):
                    has_image = True
        text = join_sep.join(parts)
        if has_image and image_placeholder:
            text = f"{image_placeholder} {text}".strip()
        return text
    return str(content or "")


def extract_reasoning(message: Any) -> str:
    """从消息的额外字段或内容块中取思考文本（思考字段兼容能力）。"""
    additional = getattr(message, "additional_kwargs", None) or {}
    for key in ("reasoning_content", "reasoning"):
        value = additional.get(key)
        if isinstance(value, str) and value:
            return value
    content = getattr(message, "content", None)
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if not isinstance(block, dict) or block.get("type") not in (
                "reasoning",
                "thinking",
            ):
                continue
            text = block.get("reasoning") or block.get("thinking") or block.get("text")
            if isinstance(text, str) and text:
                parts.append(text)
        return "".join(parts)
    return ""


def extract_query(args: Any) -> str:
    """从工具参数里取展示用的检索词。"""
    if isinstance(args, str):
        return args.strip()
    if isinstance(args, dict):
        query = args.get("query")
        if isinstance(query, str):
            return query.strip()
        values = [str(v) for v in args.values() if isinstance(v, (str, int, float))]
        return " ".join(values).strip()
    return ""


__all__ = ["content_to_text", "extract_query", "extract_reasoning"]
