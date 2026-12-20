"""工具能力：工具注册/合并抽象 + 通用 web_search 默认实现。

工具是"基础能力会随业务演进"的典型：通用模式默认带 web_search，
专用模式可追加自己的工具（如考据的 retrieve_lore）。新增/替换基础工具只改这里，
并同步 idoc/Agent能力分层设计.md。
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Iterable

import httpx
from langchain_core.tools import BaseTool, tool

from shared.capabilities.citations import attach_refs, format_catalog
from shared.text import clean_snippet, content_to_text

DEFAULT_SEARCH_URL = "https://uapis.cn/api/v1/search/aggregate"

# 从非结构化文本里兜底提取 URL 时排除常见中英文标点，避免把标点带进链接。
_URL_FALLBACK_RE = re.compile(r"https?://[^\s<>\"'，。；、）】]+")


def _clip_tool_output(text: str, limit: int) -> str:
    if limit <= 0 or len(text) <= limit:
        return text
    return text[:limit].rstrip() + f"\n…（工具结果过长已截断，原 {len(text)} 字）"


def normalize_web_sources(results: Any, limit: int = 5) -> list[dict[str, Any]]:
    """把聚合搜索结果规范化为可点击的来源列表。"""
    items: Any = results
    if isinstance(items, str):
        try:
            items = json.loads(items)
        except Exception:
            urls = _URL_FALLBACK_RE.findall(items)
            items = [{"url": url} for url in urls]
    if isinstance(items, dict):
        if isinstance(items.get("results"), list):
            items = items["results"]
        else:
            items = list(items.values())
    if not isinstance(items, list):
        return []
    sources: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        if len(sources) >= limit:
            break
        if isinstance(item, dict):
            url = str(item.get("url") or item.get("link") or item.get("href") or "").strip()
            title = clean_snippet(item.get("title") or item.get("name") or url or "网页结果")
            snippet = clean_snippet(
                item.get("snippet")
                or item.get("summary")
                or item.get("content")
                or item.get("description")
                or ""
            )[:160]
        elif isinstance(item, str):
            text = item.strip()
            if not text:
                continue
            match = _URL_FALLBACK_RE.search(text)
            url = match.group(0) if match else ""
            title = clean_snippet(text)[:80]
            snippet = clean_snippet(text)[:160]
        else:
            continue
        key = url or title
        if not key or key in seen:
            continue
        seen.add(key)
        source: dict[str, Any] = {
            "source": title[:80] or url or "网页结果",
            "location": url or "网页",
        }
        if snippet:
            source["snippet"] = snippet
        if url:
            source["url"] = url
        sources.append(source)
    return sources


@tool(
    "web_search",
    description="智能搜索任何你想搜索的东西（时效性信息、外部资料等）。",
    response_format="content_and_artifact",
)
async def web_search(query: str) -> tuple[str, dict[str, Any]]:
    """调用聚合搜索接口，返回正文与规范化来源。"""
    url = os.getenv("UAPIS_API_URL", DEFAULT_SEARCH_URL)
    headers: dict[str, str] = {}
    if api_key := os.getenv("UAPIS_API_KEY"):
        headers["Authorization"] = f"Bearer {api_key}"
    timeout = float(os.getenv("SEARCH_TIMEOUT_MS", "10000")) / 1000
    max_chars = int(os.getenv("WEB_SEARCH_MAX_CHARS", "2000"))
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, json={"query": query}, headers=headers)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        return f"搜索失败：{exc}", {"sources": [], "status": "error", "summary": f"搜索失败：{exc}"[:120]}
    if "error" in data:
        return f"搜索失败：{data['error']}", {
            "sources": [], "status": "error", "summary": f"搜索失败：{data['error']}"[:120]
        }
    sources = attach_refs(normalize_web_sources(data.get("results")))
    try:
        total = int(data.get("total_results") or 0)
    except (TypeError, ValueError):
        total = 0
    # 正文给模型看：每条来源带唯一 [n] 编号，模型据此在回答里引用；
    # 不再把原始 JSON 结果整段塞入，避免模型引用到编号之外的字符串。
    catalog = format_catalog(sources)
    text = f"搜索「{data.get('query', query)}」：结果总数 {total}"
    if catalog:
        text += f"\n以下是可引用的来源（回答中用 [编号] 标注你实际引用的来源）：\n{catalog}"
    # 工具自描述摘要与计数：基类透传即可，不再用正则去反解上面的正文文案。
    summary = f"网络搜索返回 {total} 条结果" if total else "网络搜索已完成"
    return (
        _clip_tool_output(text, max_chars),
        {
            "sources": sources,
            "status": "done",
            "summary": summary,
            "total": total,
            "shown": len(sources),
        },
    )


def merge_tools(*groups: Iterable[Any]) -> list[Any]:
    """合并多组工具，按名称去重（后者覆盖前者）。"""
    merged: dict[str, Any] = {}
    for group in groups:
        for item in group or []:
            name = getattr(item, "name", None) or (
                item if isinstance(item, str) else str(item)
            )
            merged[str(name)] = item
    return list(merged.values())


__all__ = ["web_search", "normalize_web_sources", "merge_tools", "DEFAULT_SEARCH_URL"]
