import logging

from fastapi import APIRouter

from app.common.config import ENV_PATH  # noqa: F401  导入即加载项目 .env
from app.models.schemas import ModelOption
from bailian import BailianClient, select_models

logger = logging.getLogger(__name__)
router = APIRouter()

# 当前业务实际使用的模型，按展示优先级排列（不放在 env 中）。
PREFERRED_MODELS: list[str] = [
    "qwen4-max",
    "qwen3.5-omni-plus",
    "deepseek-v4.1-flash",
    "qwen-mt-flash",
    "decision-model",
]
# 只暴露文本与多模态；扩展时在此追加类型即可。
EXPOSED_TYPES: list[str] = ["Text", "Multimodal"]
RESULT_LIMIT = 5

# 额度接口不可用时的兜底模型类型，键与 PREFERRED_MODELS 一一对应。
DEFAULT_MODEL_TYPES: dict[str, str] = {
    "qwen4-max": "Text",
    "qwen3.5-omni-plus": "Multimodal",
    "deepseek-v4.1-flash": "Text",
    "qwen-mt-flash": "Text",
    "decision-model": "Text",
}


def _default_models() -> list[ModelOption]:
    """构造默认模型列表，额度字段留空由前端提示。"""
    return [
        ModelOption(
            model=model,
            type=DEFAULT_MODEL_TYPES.get(model, "Text"),
            remaining=0,
            total=0,
        )
        for model in PREFERRED_MODELS[:RESULT_LIMIT]
    ]


@router.get("/models", response_model=list[ModelOption])
async def list_available_models() -> list[ModelOption]:
    """返回前端可选的 5 个模型：优先当前使用模型，且剩余额度大于 0。

    额度接口不可用时回退到默认模型，额度字段留空由前端提示。
    """
    try:
        quotas = BailianClient().list_free_tier_quotas()
        selected = select_models(
            quotas,
            types=EXPOSED_TYPES,
            preferred=PREFERRED_MODELS,
            limit=RESULT_LIMIT,
        )
        return [
            ModelOption(
                model=item["model"],
                type=item["type"],
                remaining=item["remaining"],
                total=item["total"],
                remaining_percent=item.get("remaining_percent"),
                usage_percent=item.get("usage_percent"),
                expires_at=item.get("expires_at"),
            )
            for item in selected
        ]
    except Exception:
        logger.exception("查询可选模型失败，返回默认模型")
        return _default_models()
