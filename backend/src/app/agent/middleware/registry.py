"""中间件注册/合并抽象：纯函数，不 import 任何具体中间件。

中间件顺序有 onion 语义（before 正序、after 逆序、wrap 首个最外层），
且 langchain 按 name 去重、同名会 AssertionError。merge_middleware 以 dict 保序去重：
基础中间件在前、专用中间件追加在后，同名以专用覆盖，保证顺序确定。

新增中间件不改本模块——在 middleware/__init__.py 的 base_middleware() 或模式
config.extra_middleware 装配即可（见方案 v2 §5.2）。
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any


def _middleware_name(item: Any) -> str:
    """取中间件名称：优先 name 属性，其次类名。"""
    name = getattr(item, "name", None)
    if isinstance(name, str) and name:
        return name
    return type(item).__name__


def merge_middleware(*groups: Iterable[Any]) -> list[Any]:
    """按 name 去重合并中间件，保持基础在前、专用在后；同名后者覆盖前者。"""
    merged: dict[str, Any] = {}
    for group in groups:
        for item in group or []:
            merged[_middleware_name(item)] = item
    return list(merged.values())


__all__ = ["merge_middleware"]
