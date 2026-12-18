"""Milvus 向量库封装。

Milvus Lite 阶段只做稠密检索；sparse 字段与混合检索（BM25 + RRF）作为
后续扩展，切到 Standalone 后再启用。建库与查询共用 genshin.rag.embeddings。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from pymilvus import DataType, MilvusClient

from genshin.common.config import (
    COLLECTION_NAME,
    EMBEDDING_DIM,
    EMBEDDING_MODEL,
    INGEST_STATE_PATH,
    MILVUS_TOKEN,
    MILVUS_URI,
)

_client: MilvusClient | None = None

OUTPUT_FIELDS = ["content", "source", "page", "doc_type", "chunk_index"]


def get_client() -> MilvusClient:
    global _client
    if _client is None:
        kwargs: dict[str, Any] = {"uri": MILVUS_URI}
        if MILVUS_TOKEN:
            kwargs["token"] = MILVUS_TOKEN
        _client = MilvusClient(**kwargs)
        ensure_collection(_client)
    return _client


def ensure_collection(client: MilvusClient | None = None) -> None:
    client = client or get_client()
    if client.has_collection(collection_name=COLLECTION_NAME):
        return
    schema = client.create_schema(auto_id=False)
    schema.add_field(field_name="id", datatype=DataType.VARCHAR, max_length=64, is_primary=True)
    schema.add_field(field_name="content", datatype=DataType.VARCHAR, max_length=4096)
    schema.add_field(field_name="dense", datatype=DataType.FLOAT_VECTOR, dim=EMBEDDING_DIM)
    schema.add_field(field_name="source", datatype=DataType.VARCHAR, max_length=256)
    schema.add_field(field_name="page", datatype=DataType.INT32)
    schema.add_field(field_name="doc_type", datatype=DataType.VARCHAR, max_length=32)
    schema.add_field(field_name="chunk_index", datatype=DataType.INT32)

    index_params = client.prepare_index_params()
    index_params.add_index(field_name="dense", index_type="AUTOINDEX", metric_type="COSINE")
    client.create_collection(
        collection_name=COLLECTION_NAME,
        schema=schema,
        index_params=index_params,
    )


def _stable_id(chunk: dict) -> str:
    return hashlib.sha256(str(chunk.get("id", chunk.get("content", ""))).encode("utf-8")).hexdigest()


def _collection_has_field(client: MilvusClient, field_name: str) -> bool:
    info = client.describe_collection(collection_name=COLLECTION_NAME)
    return any(field.get("name") == field_name for field in info.get("fields", []))


def upsert_chunks(chunks: list[dict], vectors: list[list[float]]) -> int:
    if not chunks:
        return 0
    client = get_client()
    # 旧 collection 仍带有 asset_url 字段时写空值兼容；新 collection 不再建该字段。
    legacy_asset_url = _collection_has_field(client, "asset_url")
    rows = []
    for chunk, vector in zip(chunks, vectors):
        row = {
            "id": _stable_id(chunk),
            "content": chunk.get("content", "")[:4096],
            "dense": vector,
            "source": str(chunk.get("source", ""))[:256],
            "page": int(chunk.get("page", 0) or 0),
            "doc_type": str(chunk.get("doc_type", "pdf"))[:32],
            "chunk_index": int(chunk.get("chunk_index", 0) or 0),
        }
        if legacy_asset_url:
            row["asset_url"] = ""
        rows.append(row)
    result = client.upsert(collection_name=COLLECTION_NAME, data=rows)
    client.flush(collection_name=COLLECTION_NAME)
    return int(result.get("upsert_count", len(rows)))


def delete_by_source(source: str) -> None:
    """素材变更时先删除旧向量，再写入新向量，避免残留。"""
    client = get_client()
    if not client.has_collection(collection_name=COLLECTION_NAME):
        return
    client.delete(
        collection_name=COLLECTION_NAME,
        filter=f'source == "{source}"',
    )


def search(query_vector: list[float], top_k: int = 6) -> list[dict]:
    client = get_client()
    if not client.has_collection(collection_name=COLLECTION_NAME):
        return []
    client.load_collection(collection_name=COLLECTION_NAME)
    hits = client.search(
        collection_name=COLLECTION_NAME,
        data=[query_vector],
        anns_field="dense",
        limit=top_k,
        output_fields=OUTPUT_FIELDS,
    )
    return [hit["entity"] for hit in (hits[0] if hits else [])]


def get_status() -> dict:
    """供 /api/v1/rag/status 使用；不触发任何 OCR 或建库。"""
    status: dict[str, Any] = {
        "collection": COLLECTION_NAME,
        "embedding_model": EMBEDDING_MODEL,
        "exists": False,
        "count": 0,
        "sources": [],
    }
    try:
        client = get_client()
        status["exists"] = client.has_collection(collection_name=COLLECTION_NAME)
        if status["exists"]:
            # Milvus Lite 下未加载的 collection 统计恒为 0，需先 load 再读真实条数。
            client.load_collection(collection_name=COLLECTION_NAME)
            stats = client.get_collection_stats(collection_name=COLLECTION_NAME)
            status["count"] = stats.get("row_count", 0)
    except Exception as exc:  # 向量库不可用时返回可用信息，不让接口 500
        status["error"] = str(exc)
        return status

    if INGEST_STATE_PATH.exists():
        try:
            state = json.loads(INGEST_STATE_PATH.read_text(encoding="utf-8"))
            status["sources"] = sorted(state.get("sources", {}).keys())
        except (OSError, ValueError):
            pass
    return status
