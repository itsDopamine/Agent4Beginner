"""RAG 状态与维护路由（按 rag_id 参数化）。

旧路径 /rag/status|update|reload 保留为默认 genshin 的别名；
新路径 /rag/{rag_id}/status|update|reload 服务任意已注册 profile。
维护接口默认由 RAG_<ID>_ONLINE_UPDATE / GENSHIN_RAG_ONLINE_UPDATE=false 关闭，
开启后需登录账号且命中该 profile 的白名单；接口与 CLI 共用 RagUpdateService。
"""

from __future__ import annotations

import asyncio
import threading
from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from app.api.deps import get_user_id
from app.core.schemas import RagUpdateRequest
from app.rag.config import RagProfile, default_profile, get_profile
from app.rag.retriever import get_cache_stats
from app.rag.updater import RagUpdateService, RebuildRequired, UpdateFailed
from app.rag.vectorstore import get_status, reload_client

router = APIRouter()
_update_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _resolve_profile(rag_id: str) -> RagProfile:
    try:
        return get_profile(rag_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _lock_for(rag_id: str) -> threading.Lock:
    with _locks_guard:
        lock = _update_locks.get(rag_id)
        if lock is None:
            lock = threading.Lock()
            _update_locks[rag_id] = lock
        return lock


def _require_admin_for(request: Request, profile: RagProfile) -> str:
    """维护接口身份闸门：默认关闭；开启后仅允许该 profile 白名单登录账号。"""
    if not profile.online_update_enabled:
        raise HTTPException(status_code=404, detail="知识库维护接口未启用")
    user_id = get_user_id(request)
    account = getattr(request.state, "account", None)
    if not account:
        raise HTTPException(status_code=403, detail="知识库维护需要登录账号")
    if not profile.online_update_users:
        raise HTTPException(status_code=403, detail="未配置知识库维护用户白名单")
    if user_id not in profile.online_update_users:
        raise HTTPException(status_code=403, detail="当前账号无知识库维护权限")
    return user_id


def require_rag_admin(request: Request) -> str:
    """默认知识库维护闸门（旧路径别名）。"""
    return _require_admin_for(request, default_profile())


def require_rag_admin_for(rag_id: str, request: Request) -> str:
    """按 rag_id 的维护闸门。"""
    return _require_admin_for(request, _resolve_profile(rag_id))


def build_update_service(rag_id: str = "genshin") -> RagUpdateService:
    """独立工厂，便于测试替换，也避免路由层缓存配置。"""
    return RagUpdateService(profile=_resolve_profile(rag_id))


def _status(profile: RagProfile) -> dict[str, Any]:
    status = get_status(profile)
    status["cache"] = get_cache_stats(profile)
    status["online_update_enabled"] = profile.online_update_enabled
    return status


async def _update(rag_id: str, payload: RagUpdateRequest) -> dict[str, Any]:
    lock = _lock_for(rag_id)
    if not lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="已有知识库更新任务正在执行")
    try:
        result = await asyncio.to_thread(
            build_update_service(rag_id).update,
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
        lock.release()


async def _reload(rag_id: str) -> dict[str, Any]:
    profile = _resolve_profile(rag_id)
    await asyncio.to_thread(reload_client, profile)
    status = _status(profile)
    status["reloaded"] = True
    return status


# 旧路径别名：默认服务 genshin profile
@router.get("/rag/status")
async def rag_status():
    return _status(default_profile())


@router.post("/rag/update")
async def rag_update(
    payload: RagUpdateRequest,
    _user_id: str = Depends(require_rag_admin),
):
    return await _update("genshin", payload)


@router.post("/rag/reload")
async def rag_reload(_user_id: str = Depends(require_rag_admin)):
    return await _reload("genshin")


# 按实例参数化的路径
@router.get("/rag/{rag_id}/status")
async def rag_profile_status(rag_id: str):
    return _status(_resolve_profile(rag_id))


@router.post("/rag/{rag_id}/update")
async def rag_profile_update(
    rag_id: str,
    payload: RagUpdateRequest,
    _user_id: str = Depends(require_rag_admin_for),
):
    return await _update(rag_id, payload)


@router.post("/rag/{rag_id}/reload")
async def rag_profile_reload(
    rag_id: str,
    _user_id: str = Depends(require_rag_admin_for),
):
    return await _reload(rag_id)
