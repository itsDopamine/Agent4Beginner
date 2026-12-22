"""Agent 能力抽象契约：只定义"能力长什么样"，零实现、零配置读取。

把契约从具体实现中物理分离出来（见 idoc/后端项目结构优化方案 v2 §5.3）：
- 新增工具/中间件/模型工厂时，实现方按契约对齐，类型检查即可发现签名不符；
- 本模块不 import 任何具体能力，也不读 .env，杜绝循环依赖与 import 副作用。

契约刻意保持宽松：LangChain 的 tool / AgentMiddleware 是外部类型，这里用结构化
Protocol 描述"我们依赖的最小形状"，而非重新发明框架类型。新增能力不必继承这些
Protocol（结构化类型无需显式 implements），只要形状匹配即可。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class ToolLike(Protocol):
    """工具的最小契约：有 name，可被 agent 调用。"""

    name: str

    async def ainvoke(self, input: Any, *args: Any, **kwargs: Any) -> Any: ...


class MiddlewareFactory(Protocol):
    """中间件装配工厂：调用后产出一组中间件实例。"""

    def __call__(self) -> list[Any]: ...


# 模型工厂签名：(model 名) -> 聊天模型实例。
# 请求级开关不走工厂：由 ExtraBodyMiddleware 逐请求注入，避免按开关重建/缓存多份模型。
ModelFactory = Callable[[str], Any]

__all__ = ["ToolLike", "MiddlewareFactory", "ModelFactory"]
