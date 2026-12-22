"""百炼 qwen3-rerank 文本重排封装（OpenAI 兼容接口）。

重排只是精排增强：未配置、超时或接口异常时返回 None，由检索层自动降级为 RRF 结果。
官方说明 relevance_score 仅在本次请求内相对有效，不能作为跨请求的绝对阈值。
"""

from __future__ import annotations

import os

import httpx

from app.core.logging import logger
from app.rag.config import RagProfile, default_profile

# 共享的 HTTP 客户端：每次检索都可能触发一次重排，复用连接池省掉重复握手。
_http_client = httpx.Client()


def rerank(
    query: str,
    hits: list[dict],
    top_k: int,
    profile: RagProfile | None = None,
) -> list[dict] | None:
    """按相关度重排候选块；失败时返回 None。"""
    if not hits:
        return []
    p = profile or default_profile()
    if not p.rerank_enabled or not p.rerank_url:
        logger.warning("未配置重排接口地址，跳过重排")
        return None
    api_key = os.getenv("DASHSCOPE_API_KEY")
    if not api_key:
        logger.warning("未配置 DASHSCOPE_API_KEY，跳过重排")
        return None

    payload = {
        "model": p.rerank_model,
        "query": query,
        "documents": [str(hit.get("content", ""))[:4000] for hit in hits],
        "top_n": top_k,
        "return_documents": False,
    }
    try:
        response = _http_client.post(
            p.rerank_url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=p.rerank_timeout,
        )
        response.raise_for_status()
        data = response.json()
    except Exception as exc:
        logger.warning("重排调用失败，降级为 RRF 结果: %s", exc)
        return None

    if data.get("error") or data.get("code"):
        logger.warning("重排接口返回错误，降级为 RRF 结果: %s", data.get("error") or data.get("message"))
        return None

    results = data.get("results")
    if not isinstance(results, list) or not results:
        logger.warning("重排返回空结果，降级为 RRF 结果")
        return None

    ordered: list[dict] = []
    seen: set[int] = set()
    for item in results:
        try:
            index = int(item.get("index"))
        except (TypeError, ValueError):
            continue
        if index < 0 or index >= len(hits) or index in seen:
            continue
        seen.add(index)
        hit = dict(hits[index])
        score = item.get("relevance_score")
        if score is not None:
            hit["relevance_score"] = score
        ordered.append(hit)
        if len(ordered) >= top_k:
            break
    return ordered or None
