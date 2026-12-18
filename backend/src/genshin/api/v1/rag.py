"""RAG 状态查询。

OCR/入库是离线脚本的职责，服务运行时不会调用 MinerU。
原始素材仅作为离线输入，不对外提供访问接口。
"""

from fastapi import APIRouter

from genshin.rag.vectorstore import get_status

router = APIRouter()


@router.get("/rag/status")
async def rag_status():
    return get_status()
