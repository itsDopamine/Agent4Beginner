"""工具注册/合并抽象：纯函数，不 import 任何具体工具。

新增工具不改本模块——只需在 tools/__init__.py 的 BUILTIN_TOOLS 或在某个模式的
ModeConfig.tools 里登记（见 idoc/后端项目结构优化方案 v2 §5.1）。
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from app.agent.contracts import ToolLike


def merge_tools(*groups: Iterable[Any]) -> list[Any]:
    """合并多组工具，按名称去重（后者覆盖前者）。

    按 name 去重是鲁棒性不变量：重复注册同名工具不报错、不产生重复调用。
    """
    merged: dict[str, Any] = {}
    for group in groups:
        for item in group or []:
            name = getattr(item, "name", None) or (
                item if isinstance(item, str) else str(item)
            )
            merged[str(name)] = item
    return list(merged.values())


__all__ = ["merge_tools", "ToolLike"]
