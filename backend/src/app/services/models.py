"""统一模型列表服务：查询当前模型网关额度、TTL 缓存、失败兜底、手动刷新。

模型清单、类型、排除项等供应商相关配置集中在 app/core/config.py，本服务只读配置；
更换模型网关时改配置与 bailian SDK 适配层，本文件逻辑不变。
"""

from __future__ import annotations

import asyncio
import os
import threading

from app.core.cache import TTLCache
from app.core.config import (
    EXPOSED_MODEL_TYPES,
    MODEL_TYPES,
    MODELS_EXCLUDE,
    PREFERRED_MODELS,
    RESULT_LIMIT,
)
from app.core.logging import logger
from app.core.schemas import ModelOption
from app.infrastructure.bailian import BailianClient, select_models

MODELS_CACHE_TTL = max(0.0, float(os.getenv("AGENT_MODELS_CACHE_TTL", "300")))

_models_cache = TTLCache(maxsize=1, ttl=MODELS_CACHE_TTL) if MODELS_CACHE_TTL > 0 else None
_last_good_models: list[dict] | None = None

# 百炼客户端复用同一个连接池：每次 _fetch_models_sync 新建实例会让
# BailianClient.http 的连接池形同虚设（每次查询都重新 TCP + TLS 握手）。
_bailian_client: BailianClient | None = None
_bailian_client_lock = threading.Lock()


def _get_bailian_client() -> BailianClient:
    """返回进程内共享的百炼客户端（懒创建，兼容 to_thread 并发调用）。"""
    global _bailian_client
    if _bailian_client is None:
        with _bailian_client_lock:
            if _bailian_client is None:
                _bailian_client = BailianClient()
    return _bailian_client


def _default_models() -> list[dict]:
    return [
        {
            "model": model,
            "type": MODEL_TYPES.get(model, "Text"),
            "remaining": 0,
            "total": 0,
        }
        for model in PREFERRED_MODELS[:RESULT_LIMIT]
    ]


def _fetch_models_sync() -> list[dict]:
    quotas = _get_bailian_client().list_free_tier_quotas()
    selected = select_models(
        quotas,
        types=EXPOSED_MODEL_TYPES,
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


__all__ = ["list_models"]
