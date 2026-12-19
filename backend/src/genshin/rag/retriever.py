"""在线检索：混合召回 → RRF → 可选重排 → 带来源引用的上下文。

这里不调用 MinerU，也不做 OCR；素材解析早已在离线阶段完成。
"""

from __future__ import annotations

import time

from genshin.common.config import CANDIDATE_K, FUSED_K, HYBRID_ENABLED, RERANK_ENABLED, TOP_K
from genshin.common.logger import logger
from genshin.rag.embeddings import get_embeddings
from genshin.rag.rerank import rerank
from genshin.rag.vectorstore import search

LOCATION_LABELS = {"table": "表格图", "graph": "人物关系图"}


def get_hits(
    query: str,
    top_k: int = TOP_K,
    *,
    use_rerank: bool | None = None,
    hybrid: bool | None = None,
) -> list[dict]:
    """检索并返回候选块；可覆盖是否启用混合检索/重排，供评估脚本对比。"""
    started = time.perf_counter()
    rerank_on = RERANK_ENABLED if use_rerank is None else use_rerank
    hybrid_on = HYBRID_ENABLED if hybrid is None else hybrid
    query_vector = get_embeddings().embed_query(query)
    fetch_limit = max(FUSED_K, top_k) if rerank_on else top_k
    hits = search(
        query_vector,
        query_text=query,
        limit=fetch_limit,
        candidates=max(CANDIDATE_K, top_k),
        hybrid=hybrid_on,
    )

    reranked = False
    if rerank_on and hits:
        ordered = rerank(query, hits, top_k)
        if ordered is not None:
            hits = ordered
            reranked = True
    hits = hits[:top_k]
    logger.info(
        "知识库检索: query=%r mode=%s hits=%s reranked=%s 耗时=%.2fs",
        query,
        "hybrid" if hybrid_on else "dense",
        len(hits),
        reranked,
        time.perf_counter() - started,
    )
    return hits


def retrieve(query: str, top_k: int = TOP_K) -> str:
    """返回可直接注入提示词的资料片段；失败时返回可读提示而非抛异常。"""
    try:
        hits = get_hits(query, top_k)
    except Exception as exc:
        logger.error("检索知识库失败: %s", exc)
        return "知识库暂不可用，请检查向量库是否已初始化。"

    if not hits:
        return "知识库中没有相关内容。"

    blocks = []
    seen: set[str] = set()
    for hit in hits:
        content = hit.get("content", "").strip()
        if not content or content in seen:
            continue
        seen.add(content)
        source = hit.get("source", "未知来源")
        page = hit.get("page", 0)
        doc_type = hit.get("doc_type", "pdf")
        if doc_type == "pdf" and page:
            location = f"p.{page}"
        else:
            location = LOCATION_LABELS.get(doc_type, doc_type)
        blocks.append(f"【{len(blocks) + 1}】来源：{source}（{location}）\n{content}")
    return "\n\n".join(blocks) if blocks else "知识库中没有相关内容。"
