"""来源引用编号：一次回答内给工具来源分配全局唯一的 [n] 编号。

设计要点（用户确认的语义）：
- 参考来源由模型引用驱动：工具只提供真实来源元数据，模型在正文里用 [n] 选择引用哪些来源；
- 编号在工具产出结果时分配，工具正文（喂给模型）与 artifact.sources（透给前端）共用同一编号，
  前端据此把正文里的 [n] 精确匹配到来源卡片，没被引用的来源不展示；
- 分配器通过 ContextVar 注入，每次请求绑定一个新实例，天然隔离并发请求；工具无需新增参数；
- 独立调用工具（单测/脚本）时惰性回退到一次性实例，编号仍从 1 开始，不报错。

新增会产出来源的工具时，只需调用 attach_refs() 与 format_catalog()，不关心编号如何分配。
变更时同步 idoc/Agent能力分层设计.md。
"""

from __future__ import annotations

import re
import threading
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

# 正文引用标记：兼容半角 [1] 与全角【1】。中文模型常按语境输出全角，
# 只认半角会让来源区永远为空；前端 utils/citations.ts 须保持同一规则。
CITATION_RE = re.compile(r"\[(\d+)\]|【(\d+)】")


def citation_refs(text: str) -> list[int]:
    """提取正文引用编号，兼容全角/半角，按出现顺序去重。"""
    result: list[int] = []
    seen: set[int] = set()
    for half, full in CITATION_RE.findall(text or ""):
        ref = int(half or full)
        if ref not in seen:
            seen.add(ref)
            result.append(ref)
    return result

# 模型可能一次调用多个工具、工具也可能在 to_thread 里分配编号；临界区极短，
# 用一把模块级锁保证 allocate 不会并发拿到同一编号。
_ALLOC_LOCK = threading.Lock()


@dataclass
class CitationRegistry:
    """一次回答内的引用编号分配器（单调递增，不回收）。"""

    _next: int = 1

    def allocate(self, count: int) -> list[int]:
        """分配 count 个连续编号；count <= 0 返回空列表。"""
        if count <= 0:
            return []
        with _ALLOC_LOCK:
            start = self._next
            self._next += count
        return list(range(start, start + count))


_current: ContextVar[CitationRegistry | None] = ContextVar(
    "agent_citation_registry", default=None
)


def bind_registry() -> CitationRegistry:
    """为本次回答绑定一个全新分配器；编排层在每次请求开始时调用。"""
    registry = CitationRegistry()
    _current.set(registry)
    return registry


def current_registry() -> CitationRegistry:
    """取当前分配器；非流式调用时惰性创建一次性实例，保证工具可独立调用。"""
    registry = _current.get()
    if registry is None:
        registry = CitationRegistry()
        _current.set(registry)
    return registry


def attach_refs(sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """给来源分配全局唯一 ref 并写入副本，不修改入参。

    返回的新列表与入参顺序一致，每条来源新增/覆盖 ``ref`` 字段。
    """
    refs = current_registry().allocate(len(sources))
    result: list[dict[str, Any]] = []
    for ref, source in zip(refs, sources, strict=False):
        item = dict(source)
        item["ref"] = ref
        result.append(item)
    return result


def _title_of(source: dict[str, Any]) -> str:
    return str(
        source.get("source")
        or source.get("title")
        or source.get("url")
        or "未命名来源"
    )


def _location_of(source: dict[str, Any]) -> str:
    page = source.get("page")
    if isinstance(page, int) and page > 0:
        return f"第 {page} 页"
    return str(source.get("location") or "")


def format_catalog(sources: list[dict[str, Any]], snippet_chars: int | None = None) -> str:
    """把带 ref 的来源格式化为给模型看的编号目录；无来源时返回空串。

    每条来源必须带摘要片段：模型看不到片段就无法判断该引用哪条，只会反复调用工具
    （查天气触发 16 次循环的诱因）。snippet_chars 为 None 时读全局配置，0 表示不带摘要。
    """
    if snippet_chars is None:
        from app.core.config import CATALOG_SNIPPET_CHARS

        snippet_chars = CATALOG_SNIPPET_CHARS
    from app.core.text import clean_snippet

    lines: list[str] = []
    for source in sources:
        ref = source.get("ref")
        if not isinstance(ref, int) or ref <= 0:
            continue
        line = f"[{ref}] {_title_of(source)}"
        location = _location_of(source)
        if location:
            line += f"（{location}）"
        if snippet_chars > 0:
            snippet = clean_snippet(source.get("snippet") or "")[:snippet_chars]
            if snippet:
                line += f"：{snippet}"
        lines.append(line)
    return "\n".join(lines)


__all__ = [
    "CITATION_RE",
    "citation_refs",
    "CitationRegistry",
    "bind_registry",
    "current_registry",
    "attach_refs",
    "format_catalog",
]
