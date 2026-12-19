"""模型列表：复用 bailian SDK 查询百炼免费额度，独立实现以解耦私厨服务。

额度查询耗时约 4~5 秒，结果在进程内按 TTL 缓存；前端手动刷新带 refresh=1
绕过缓存。查询失败时优先返回最近一次成功结果。
"""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter

from bailian import BailianClient, select_models
from genshin.common.config import (
    ENV_PATH,  # noqa: F401  导入即加载 backend/.env
    MODELS_CACHE_TTL,
    MODELS_EXCLUDE,
)
from genshin.models.schemas import ModelOption
from shared.cache import TTLCache

logger = logging.getLogger(__name__)
router = APIRouter()

PREFERRED_MODELS: list[str] = [
    "qwen4-max",
    "qwen3.5-omni-plus",
    "deepseek-v4.1-flash",
    "qwen-mt-flash",
    "decision-model",
]
EXPOSED_TYPES: list[str] = ["Text", "Multimodal"]
RESULT_LIMIT = 5

_models_cache = (
    TTLCache(maxsize=1, ttl=MODELS_CACHE_TTL) if MODELS_CACHE_TTL > 0 else None
)
_last_good_models: list[dict] | None = None


def _to_options(items: list[dict]) -> list[ModelOption]:
    return [ModelOption(**item) for item in items]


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


@router.get("/models", response_model=list[ModelOption])
async def list_available_models(refresh: bool = False) -> list[ModelOption]:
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
        return []
    _last_good_models = items
    if _models_cache is not None:
        _models_cache.set("models", items)
    return _to_options(items)
