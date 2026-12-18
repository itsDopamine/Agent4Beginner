"""模型列表：复用 bailian SDK 查询百炼免费额度，独立实现以解耦私厨服务。"""

import logging

from fastapi import APIRouter

from bailian import BailianClient, select_models
from genshin.common.config import ENV_PATH  # noqa: F401  导入即加载 backend/.env
from genshin.models.schemas import ModelOption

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


@router.get("/models", response_model=list[ModelOption])
async def list_available_models() -> list[ModelOption]:
    try:
        quotas = BailianClient().list_free_tier_quotas()
        selected = select_models(
            quotas,
            types=EXPOSED_TYPES,
            preferred=PREFERRED_MODELS,
            limit=RESULT_LIMIT,
        )
        return [ModelOption(**item) for item in selected]
    except Exception as exc:
        logger.warning("查询模型列表失败: %s", exc)
        return []
