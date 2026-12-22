"""能力模式注册表：Agent 元信息的单一事实源。

新增 Agent = 这里注册一行 + 前端 config/agents.ts 加一个 key + 能力分层文档登记。
"""

from __future__ import annotations

from collections.abc import Iterator

from app.agent.base import BaseMode, ModeConfig
from app.agent.modes.chef import CHEF_CONFIG
from app.agent.modes.general import GENERAL_CONFIG
from app.agent.modes.genshin import GENSHIN_CONFIG, GenshinMode

# key -> (config, mode 类)。mode 类缺省用 BaseMode。
_REGISTRY: dict[str, tuple[ModeConfig, type[BaseMode]]] = {}


def register(config: ModeConfig, mode_cls: type[BaseMode] = BaseMode) -> None:
    _REGISTRY[config.key] = (config, mode_cls)


# 内置三种模式
register(GENERAL_CONFIG)
register(CHEF_CONFIG)
register(GENSHIN_CONFIG, GenshinMode)


def get_spec(key: str) -> tuple[ModeConfig, type[BaseMode]]:
    key = (key or "general").strip() or "general"
    if key not in _REGISTRY:
        # 未知模式回退通用，避免恶意 agent 字段导致 500
        key = "general"
    return _REGISTRY[key]


def iter_modes() -> Iterator[str]:
    return iter(_REGISTRY.keys())


def mode_keys() -> list[str]:
    return list(_REGISTRY.keys())


__all__ = ["register", "get_spec", "iter_modes", "mode_keys"]
