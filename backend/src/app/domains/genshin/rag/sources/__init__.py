"""素材适配器注册表。

新增素材格式只需实现 SourceAdapter 协议并注册到这里，入库策略不感知具体格式。
外部模块可通过 ``GENSHIN_RAG_ADAPTER_MODULES`` 注入：模块暴露 ADAPTERS 列表，
或提供 register(register_fn) 函数。
"""

from __future__ import annotations

import importlib
from collections.abc import Iterable

from app.core.logging import logger
from app.domains.genshin.config import ADAPTER_MODULES
from app.domains.genshin.rag.contracts import SourceAdapter

from .image import ImageAdapter
from .ooxml import DocxAdapter, PptxAdapter, XlsxAdapter
from .pdf import PdfAdapter
from .text import TextAdapter
from .url import UrlAdapter

_REGISTRY: dict[str, SourceAdapter] = {}


def register(adapter: SourceAdapter, *, replace: bool = True) -> None:
    """注册适配器。默认允许覆盖，保证重复加载外部模块时幂等。"""
    kind = getattr(adapter, "kind", "")
    if not kind:
        raise ValueError("适配器缺少 kind")
    if kind in _REGISTRY and not replace:
        raise ValueError(f"适配器已注册：{kind}")
    previous = _REGISTRY.get(kind)
    if previous is not None and previous is not adapter:
        logger.info("RAG 素材适配器替换：%s", kind)
    _REGISTRY[kind] = adapter


def register_builtin() -> None:
    for adapter in (
        PdfAdapter(),
        ImageAdapter(),
        TextAdapter(),
        DocxAdapter(),
        PptxAdapter(),
        XlsxAdapter(),
        UrlAdapter(),
    ):
        register(adapter)


def load_external(modules: Iterable[str] | None = None) -> None:
    """按需加载外部适配器模块；模块不存在或声明非法时直接报错，避免静默失效。"""
    for module_name in modules if modules is not None else ADAPTER_MODULES:
        module = importlib.import_module(module_name)
        adapters = getattr(module, "ADAPTERS", None)
        if adapters:
            for adapter in adapters:
                register(adapter)
        register_fn = getattr(module, "register", None)
        if callable(register_fn):
            register_fn(register)


def get_adapter(kind: str) -> SourceAdapter:
    try:
        return _REGISTRY[kind]
    except KeyError as exc:
        raise ValueError(
            f"未注册的 RAG 素材类型：{kind}；已注册：{', '.join(sorted(_REGISTRY))}"
        ) from exc


def kind_for_suffix(suffix: str) -> str | None:
    normalized = suffix.lower()
    for kind, adapter in _REGISTRY.items():
        if normalized in adapter.suffixes:
            return kind
    return None


def registered_kinds() -> tuple[str, ...]:
    return tuple(sorted(_REGISTRY))


def registered_adapters() -> dict[str, SourceAdapter]:
    return dict(_REGISTRY)


register_builtin()

__all__ = [
    "get_adapter",
    "kind_for_suffix",
    "load_external",
    "register",
    "register_builtin",
    "registered_adapters",
    "registered_kinds",
]
