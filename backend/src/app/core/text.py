"""消息文本归一工具：统一分散在 session_store / genshin_lore / context 的近似实现。

供各能力模式与共享模块复用，避免同一段"提取正文"逻辑多处维护。
"""

from __future__ import annotations

import re
from typing import Any

# 搜索摘要清洗：聚合搜索常把网页里的 Markdown 图片/链接语法与裸 URL 混进 snippet，
# 且片段经常被截断成畸形语法（如 `!(!标题![`、`![(w=750&h=500)`）。这里做宽容的
# 纯文本化兜底，与前端 SourceItem.cleanSnippet 保持同一套规则。
_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]*\)")
# 畸形图片：![ 后紧跟 ( 参数 或 alt+URL，但缺右括号（被截断）
_MD_BAD_IMAGE_RE = re.compile(r"!\[[^\]]*\([^)\s]*")
# 残留的 ](url 与孤立标记（只删标记本身，不吞后面的正文）
_MD_DANGLING_RES = (
    re.compile(r"\]\([^)\s]*"),
    re.compile(r"!\["),
)
_BARE_URL_RE = re.compile(r"https?://[^\s<>\"'，。；）】]+")
_NOISE_RE = re.compile(r"[\[\]!()<>]")
_CONTROL_RE = re.compile(r"[\u0000-\u001f\u007f]")
_WS_RE = re.compile(r"\s+")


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


def clean_snippet(raw: Any) -> str:
    """把搜索摘要里的 Markdown 图片/链接语法与裸 URL 清洗成可读纯文本。

    前端有一份等价实现做兜底；这里在来源入库前先清洗一次，避免脏数据落库。
    """
    text = raw if isinstance(raw, str) else str(raw or "")
    text = _MD_IMAGE_RE.sub(" ", text)
    text = _MD_LINK_RE.sub(r"\1", text)
    text = _MD_BAD_IMAGE_RE.sub(" ", text)
    # 反复剥离孤立碎片直到稳定（覆盖嵌套、截断情形）
    for _ in range(8):
        before = text
        for pattern in _MD_DANGLING_RES:
            text = pattern.sub(" ", text)
        if text == before:
            break
    text = _BARE_URL_RE.sub(" ", text)
    text = _NOISE_RE.sub(" ", text)
    text = _CONTROL_RE.sub(" ", text)
    return _WS_RE.sub(" ", text).strip()


def clip_tool_output(text: str, limit: int) -> str:
    """把工具输出裁剪到指定字符数上限，超限附一行说明。

    工具的正文裁剪是通用能力，统一放这里；工具与模式都从 app.core.text 导入，
    不再跨模块引用私有函数，也不各自硬编码上限。
    """
    if limit <= 0 or len(text) <= limit:
        return text
    return text[:limit].rstrip() + f"\n…（工具结果过长已截断，原 {len(text)} 字）"


__all__ = [
    "clean_snippet", "content_to_text", "extract_query", "extract_reasoning",
    "clip_tool_output",
]
