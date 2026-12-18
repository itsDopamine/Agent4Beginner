"""在线检索：问题向量化 → Milvus top-k → 带来源引用的上下文。

这里不调用 MinerU，也不做 OCR；素材解析早已在离线阶段完成。
"""

from genshin.common.logger import logger
from genshin.rag.embeddings import get_embeddings
from genshin.rag.vectorstore import search


def retrieve(query: str, top_k: int = 6) -> str:
    """返回可直接注入提示词的资料片段；失败时返回可读提示而非抛异常。"""
    try:
        hits = search(get_embeddings().embed_query(query), top_k=top_k)
    except Exception as exc:
        logger.error("检索知识库失败: %s", exc)
        return "知识库暂不可用，请检查向量库是否已初始化。"

    if not hits:
        return "知识库中没有相关内容。"

    blocks = []
    for index, hit in enumerate(hits, start=1):
        source = hit.get("source", "未知来源")
        page = hit.get("page", 0)
        doc_type = hit.get("doc_type", "pdf")
        location = f"p.{page}" if doc_type == "pdf" and page else doc_type
        content = hit.get("content", "").strip()
        if not content:
            continue
        blocks.append(f"【{index}】来源：{source}（{location}）\n{content}")
    return "\n\n".join(blocks) if blocks else "知识库中没有相关内容。"
