"""应用层能力模式：general / chef / genshin。

每个模式 = 基础抽象能力 + 声明式差异（见 shared/capabilities 与 idoc/Agent能力分层设计.md）。
"""

from modes.registry import get_spec, iter_modes, mode_keys, register

__all__ = ["register", "get_spec", "iter_modes", "mode_keys"]
