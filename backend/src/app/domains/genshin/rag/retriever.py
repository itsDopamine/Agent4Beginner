"""在线检索：混合召回 → RRF → 可选重排 → 带来源引用的上下文。

这里不调用 MinerU，也不做 OCR；素材解析早已在离线阶段完成。
最终 hits 会在进程内 TTL+LRU 缓存，相同查询可跨轮次/请求复用。
"""

from __future__ import annotations

import copy
import time

from app.agent.citations import attach_refs
from app.core.cache import TTLCache
from app.core.logging import logger
from app.domains.genshin.config import (
    CANDIDATE_K,
    EMBEDDING_MODEL,
    FUSED_K,
    HYBRID_ENABLED,
    INGEST_STATE_PATH,
    RERANK_ENABLED,
    RERANK_MODEL,
    RETRIEVAL_CACHE_ENABLED,
    RETRIEVAL_CACHE_MAXSIZE,
    RETRIEVAL_CACHE_TTL,
    SCHEMA_VERSION,
    TOP_K,
)
from app.domains.genshin.rag.embeddings import get_embeddings
from app.domains.genshin.rag.rerank import rerank
from app.domains.genshin.rag.vectorstore import get_active_collection, search

LOCATION_LABELS = {"table": "表格图", "graph": "人物关系图"}
SOURCE_SNIPPET_CHARS = 160
MAX_RETURNED_SOURCES = 8

_retrieval_cache = TTLCache(maxsize=RETRIEVAL_CACHE_MAXSIZE, ttl=RETRIEVAL_CACHE_TTL)


def _cache_active() -> bool:
    return RETRIEVAL_CACHE_ENABLED and _retrieval_cache.enabled


def _index_version() -> str:
    """由入库状态文件与 schema/切块版本派生的索引版本，入库后缓存键自动失效。"""
    try:
        from app.domains.genshin.rag.splitters import SPLITTER_VERSION

        splitter_version = SPLITTER_VERSION
    except Exception:
        splitter_version = "unknown"
    try:
        stat = INGEST_STATE_PATH.stat()
        state_sig = f"{stat.st_mtime_ns}:{stat.st_size}"
    except OSError:
        state_sig = "missing"
    return f"{get_active_collection()}:{SCHEMA_VERSION}:{splitter_version}:{state_sig}"


def _cache_key(
    query: str,
    top_k: int,
    hybrid_on: bool,
    rerank_on: bool,
) -> tuple:
    normalized = " ".join(query.split()).lower()
    return (
        normalized,
        int(top_k),
        bool(hybrid_on),
        bool(rerank_on),
        get_active_collection(),
        EMBEDDING_MODEL,
        RERANK_MODEL,
        _index_version(),
    )


def get_cache_stats() -> dict:
    stats = _retrieval_cache.stats()
    stats["enabled"] = _cache_active()
    return stats


def clear_cache() -> None:
    _retrieval_cache.clear()


def get_hits(
    query: str,
    top_k: int = TOP_K,
    *,
    use_rerank: bool | None = None,
    hybrid: bool | None = None,
    use_cache: bool = True,
) -> list[dict]:
    """检索并返回候选块；可覆盖是否启用混合检索/重排，供评估脚本对比。"""
    started = time.perf_counter()
    rerank_on = RERANK_ENABLED if use_rerank is None else use_rerank
    hybrid_on = HYBRID_ENABLED if hybrid is None else hybrid
    cache_key = None
    if use_cache and _cache_active():
        cache_key = _cache_key(query, top_k, hybrid_on, rerank_on)
        cached = _retrieval_cache.get(cache_key)
        if cached is not None:
            logger.info(
                "知识库检索: query=%r mode=%s hits=%s reranked=%s 耗时=%.3fs cache=hit",
                query,
                "hybrid" if hybrid_on else "dense",
                len(cached.get("hits") or []),
                cached.get("reranked", False),
                time.perf_counter() - started,
            )
            return copy.deepcopy(cached.get("hits") or [])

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

    cache_status = "off"
    if cache_key is not None:
        # 正常空结果也可缓存；启用了重排却降级为 RRF（reranked=False 且非空）不写入，
        # 避免一次临时故障把降级结果固化 TTL 时长。
        can_store = not rerank_on or not hits or reranked
        if can_store:
            _retrieval_cache.set(
                cache_key, {"hits": copy.deepcopy(hits), "reranked": reranked}
            )
            cache_status = "miss(store)"
        else:
            cache_status = "miss(no-store)"
    logger.info(
        "知识库检索: query=%r mode=%s hits=%s reranked=%s 耗时=%.3fs cache=%s",
        query,
        "hybrid" if hybrid_on else "dense",
        len(hits),
        reranked,
        time.perf_counter() - started,
        cache_status,
    )
    return hits


def _location_for(doc_type: str, page: int) -> str:
    if doc_type == "pdf" and page:
        return f"p.{page}"
    return LOCATION_LABELS.get(doc_type, doc_type)


def retrieve_context(query: str, top_k: int = TOP_K) -> tuple[str, list[dict]]:
    """返回可直接注入提示词的资料文本，以及结构化的来源列表（含片段）。

    正文里的 [n] 与返回来源的 ref 一一对应：先按内容/来源去重、按展示上限截取，
    再统一分配全局引用编号。这样模型在回答里引用 [n] 时，前端能精确匹配到同一来源。
    """
    try:
        hits = get_hits(query, top_k)
    except Exception as exc:
        logger.error("检索知识库失败: %s", exc)
        return "知识库暂不可用，请检查向量库是否已初始化。", []

    if not hits:
        return "知识库中没有相关内容。", []

    # 先收集去重后的 "来源条目 + 正文"，去重与截断都发生在分配编号之前，
    # 保证每条来源都能拿到连续、唯一的 ref，正文编号与来源列表严格对齐。
    entries: list[tuple[dict, str]] = []
    seen_content: set[str] = set()
    seen_sources: set[tuple] = set()
    for hit in hits:
        content = str(hit.get("content", "")).strip()
        if not content or content in seen_content:
            continue
        source = str(hit.get("source", "未知来源"))
        doc_type = str(hit.get("doc_type", "pdf"))
        page_value = hit.get("page", 0)
        try:
            page = int(page_value or 0)
        except (TypeError, ValueError):
            page = 0
        location = _location_for(doc_type, page)
        chunk_index = hit.get("chunk_index")
        source_key = (source, location, chunk_index)
        if source_key in seen_sources:
            continue
        seen_content.add(content)
        seen_sources.add(source_key)
        item: dict = {
            "source": source,
            "location": location,
            "doc_type": doc_type,
            "snippet": " ".join(content.split())[:SOURCE_SNIPPET_CHARS],
        }
        if doc_type == "pdf" and page:
            item["page"] = page
        if isinstance(chunk_index, int):
            item["chunk_index"] = chunk_index
        entries.append((item, content))

    if not entries:
        return "知识库中没有相关内容。", []

    selected = entries[:MAX_RETURNED_SOURCES]
    sources = attach_refs([item for item, _ in selected])
    blocks = [
        f"[{source['ref']}] 来源：{source['source']}（{source['location']}）\n{content}"
        for source, (_, content) in zip(sources, selected, strict=False)
    ]
    return "\n\n".join(blocks), sources


def retrieve(query: str, top_k: int = TOP_K) -> str:
    """返回可直接注入提示词的资料片段；失败时返回可读提示而非抛异常。"""
    text, _ = retrieve_context(query, top_k)
    return text
