"""模型列表路由：GET /models。"""

from __future__ import annotations

from fastapi import APIRouter

from app.core.schemas import ModelOption
from app.services.models import list_models

router = APIRouter()


@router.get("/models", response_model=list[ModelOption])
async def models_endpoint(refresh: bool = False):
    return await list_models(refresh=refresh)


__all__ = ["router"]
