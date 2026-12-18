"""RAG 状态查询与原始素材访问。

OCR/入库是离线脚本的职责，服务运行时不会调用 MinerU。
"""

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from genshin.common.config import ASSETS_DIR
from genshin.rag.vectorstore import get_status

router = APIRouter()


@router.get("/rag/status")
async def rag_status():
    return get_status()


@router.get("/assets/{filename}")
async def get_asset(filename: str):
    """只暴露 assets 目录下的真实文件，防止路径穿越。"""
    target = (ASSETS_DIR / filename).resolve()
    if target.parent != ASSETS_DIR.resolve() or not target.is_file():
        raise HTTPException(status_code=404, detail="素材不存在")
    return FileResponse(target, filename=Path(filename).name)
