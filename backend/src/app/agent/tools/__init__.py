"""工具装配层：显式清单 = 当前所有默认基础工具。

设计取舍（见方案 v2 §5.4）：用显式清单而非装饰器自动注册——确定、可 grep、可测试，
不依赖 import 顺序，也不藏全局状态。新增基础工具 = 加一个文件 + 在 BUILTIN_TOOLS
追加一行；业务专属工具不进这里，放 domains/<x>/ 由模式 config.tools 引用。
"""

from app.agent.tools.registry import ToolLike, merge_tools
from app.agent.tools.web_search import web_search

# 所有模式默认获得的基础工具。模式可通过 ModeConfig.tools 追加领域工具。
BUILTIN_TOOLS: list[ToolLike] = [web_search]  # type: ignore[list-item]

__all__ = ["BUILTIN_TOOLS", "merge_tools", "web_search", "ToolLike"]
