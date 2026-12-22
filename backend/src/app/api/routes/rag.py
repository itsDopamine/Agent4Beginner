"""RAG 状态与维护路由。

OCR/入库仍以离线 CLI 为主；维护接口默认由 GENSHIN_RAG_ONLINE_UPDATE=false 关闭。
开启后需登录账号且命中 GENSHIN_RAG_UPDATE_USERS 白名单，接口与 CLI 共用
RagUpdateService，不会复制一套更新逻辑。
"""

from __future__ import annotations

import asyncio
import threading
from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from app.api.deps import get_user_id
from app.core.schemas import RagUpdateRequest
from app.domains.genshin.config import ONLINE_UPDATE_ENABLED, ONLINE_UPDATE_USERS
from app.domains.genshin.rag.retriever import get_cache_stats
from app.domains.genshin.rag.updater import (
    RagUpdateService,
    RebuildRequired,
    UpdateFailed,
)
from app.domains.genshin.rag.vectorstore import get_status, reload_client

router = APIRouter()
_update_lock = threading.Lock()


def require_rag_admin(request: Request) -> str:
    """维护接口身份闸门：默认关闭；开启后仅允许白名单登录账号。"""
    if not ONLINE_UPDATE_ENABLED:
        raise HTTPException(status_code=404, detail="知识库维护接口未启用")
    user_id = get_user_id(request)
    account = getattr(request.state, "account", None)
    if not account:
        raise HTTPException(status_code=403, detail="知识库维护需要登录账号")
    if not ONLINE_UPDATE_USERS:
        raise HTTPException(status_code=403, detail="未配置知识库维护用户白名单")
    if user_id not in ONLINE_UPDATE_USERS:
        raise HTTPException(status_code=403, detail="当前账号无知识库维护权限")
    return user_id


def build_update_service() -> RagUpdateService:
    """独立工厂，便于测试替换，也避免路由层缓存配置。"""
    return RagUpdateService()


@router.get("/rag/status")
async def rag_status():
    status = get_status()
    status["cache"] = get_cache_stats()
    status["online_update_enabled"] = ONLINE_UPDATE_ENABLED
    return status


@router.post("/rag/update")
async def rag_update(
    payload: RagUpdateRequest,
    _user_id: str = Depends(require_rag_admin),
):
    if not _update_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="已有知识库更新任务正在执行")
    try:
        result = await asyncio.to_thread(
            build_update_service().update,
            payload.mode,
            dry_run=payload.dry_run,
            force=payload.force,
            only_ids=set(payload.only_ids) if payload.only_ids else None,
            target_collection=payload.collection,
        )
        return asdict(result)
    except RebuildRequired as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UpdateFailed as exc:
        raise HTTPException(
            status_code=500,
            detail={"message": str(exc), "result": asdict(exc.result)},
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        _update_lock.release()


@router.post("/rag/reload")
async def rag_reload(_user_id: str = Depends(require_rag_admin)):
    """清连接缓存与检索缓存，让全量重建后的 collection 立即生效。"""
    await asyncio.to_thread(reload_client)
    status: dict[str, Any] = get_status()
    status["cache"] = get_cache_stats()
    status["reloaded"] = True
    return status
