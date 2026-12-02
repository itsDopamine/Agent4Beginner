"""模型筛选与排序工具：与业务无关，纯函数，便于扩展。"""

from __future__ import annotations

from collections.abc import Sequence

from .client import QuotaRecord


def select_models(
    quotas: Sequence[QuotaRecord],
    *,
    types: Sequence[str] = ("Text", "Multimodal"),
    preferred: Sequence[str] = (),
    limit: int = 5,
    require_remaining: bool = True,
) -> list[QuotaRecord]:
    """筛选可用模型并排序。

    筛选条件按顺序叠加：
    1. 类型属于 types（默认文本 + 多模态）；
    2. require_remaining=True 时，剩余额度必须大于 0。

    排序优先级：
    1. 命中 preferred 的模型靠前，且按 preferred 中的先后顺序排列；
    2. 剩余额度从大到小；
    3. 模型 ID 字母序，保证结果稳定。

    Args:
        quotas: list_free_tier_quotas() 的返回值。
        types: 允许的模型类型，扩展新类型只需修改此处入参。
        preferred: 优先展示的模型 ID 列表。
        limit: 最多返回条数。
        require_remaining: 是否过滤掉无剩余额度的模型。

    Returns:
        排序后的模型额度列表。
    """
    allowed = set(types)
    rank = {name: index for index, name in enumerate(preferred)}

    candidates = [item for item in quotas if item.get("type") in allowed]
    if require_remaining:
        candidates = [item for item in candidates if (item.get("remaining") or 0) > 0]

    candidates.sort(
        key=lambda item: (
            rank.get(item["model"], len(rank)),
            -(item.get("remaining") or 0),
            item["model"],
        )
    )
    return candidates[:limit]
