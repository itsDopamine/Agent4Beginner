"""统一模型列表服务：查询百炼额度、TTL 缓存、失败兜底、手动刷新。

以原 genshin 版 models.py（更完整）为基线，私厨也获得缓存，解决每次查外网 4~5s。
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

from bailian import BailianClient, select_models
from shared.cache import TTLCache
from shared.common_logger import logger
from shared.schemas import ModelOption

PREFERRED_MODELS: list[str] = [
    "qwen4-max",
    "qwen3.5-omni-plus",
    "deepseek-v4.1-flash",
    "qwen-mt-flash",
    "decision-model",
]
EXPOSED_TYPES: list[str] = ["Text", "Multimodal"]
RESULT_LIMIT = 5

DEFAULT_MODEL_TYPES: dict[str, str] = {
    "qwen4-max": "Text",
    "qwen3.5-omni-plus": "Multimodal",
    "deepseek-v4.1-flash": "Text",
    "qwen-mt-flash": "Text",
    "decision-model": "Text",
}

MODELS_CACHE_TTL = max(0.0, float(os.getenv("AGENT_MODELS_CACHE_TTL", "300")))
MODELS_EXCLUDE = {
    name.strip().lower()
    for name in (os.getenv("AGENT_MODELS_EXCLUDE") or "qwen-mt-flash,decision-model").split(",")
    if name.strip()
}

_models_cache = TTLCache(maxsize=1, ttl=MODELS_CACHE_TTL) if MODELS_CACHE_TTL > 0 else None
_last_good_models: list[dict] | None = None


def _default_models() -> list[dict]:
    return [
        {
            "model": model,
            "type": DEFAULT_MODEL_TYPES.get(model, "Text"),
            "remaining": 0,
            "total": 0,
        }
        for model in PREFERRED_MODELS[:RESULT_LIMIT]
    ]


def _fetch_models_sync() -> list[dict]:
    quotas = BailianClient().list_free_tier_quotas()
    selected = select_models(
        quotas,
        types=EXPOSED_TYPES,
        preferred=PREFERRED_MODELS,
        limit=RESULT_LIMIT + len(MODELS_EXCLUDE),
    )
    items: list[dict] = []
    for item in selected:
        if str(item.get("model", "")).lower() in MODELS_EXCLUDE:
            continue
        items.append(
            {
                "model": item["model"],
                "type": item["type"],
                "remaining": item["remaining"],
                "total": item["total"],
                "remaining_percent": item.get("remaining_percent"),
                "usage_percent": item.get("usage_percent"),
                "expires_at": item.get("expires_at"),
            }
        )
        if len(items) >= RESULT_LIMIT:
            break
    return items


def _to_options(items: list[dict]) -> list[ModelOption]:
    return [ModelOption(**item) for item in items]


async def list_models(*, refresh: bool = False) -> list[ModelOption]:
    """返回可选模型列表：命中缓存直接返回；失败时优先最近一次成功结果。"""
    global _last_good_models
    if not refresh and _models_cache is not None:
        cached = _models_cache.get("models")
        if cached is not None:
            return _to_options(cached)
    try:
        items = await asyncio.to_thread(_fetch_models_sync)
    except Exception as exc:
        logger.warning("查询模型列表失败: %s", exc)
        if _last_good_models is not None:
            return _to_options(_last_good_models)
        return _to_options(_default_models())
    _last_good_models = items
    if _models_cache is not None:
        _models_cache.set("models", items)
    return _to_options(items)


__all__ = ["list_models", "PREFERRED_MODELS", "EXPOSED_TYPES", "RESULT_LIMIT"]
