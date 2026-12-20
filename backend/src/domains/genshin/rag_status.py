"""RAG 状态查询。

OCR/入库是离线脚本的职责，服务运行时不会调用 MinerU。
原始素材仅作为离线输入，不对外提供访问接口。
返回当前 collection 的 schema 版本、混合检索/重排开关、各素材入库状态与检索缓存统计。
"""

from fastapi import APIRouter

from domains.genshin.rag.retriever import get_cache_stats
from domains.genshin.rag.vectorstore import get_status

router = APIRouter()


@router.get("/rag/status")
async def rag_status():
    status = get_status()
    status["cache"] = get_cache_stats()
    return status
