"""Milvus 向量库封装（collection v2，支持运行时热切换）。

schema 同时包含 dense（稠密向量）与 BM25 Function 生成的 sparse（稀疏向量），
检索走 dense + BM25 混合召回 + RRF 融合。Milvus Lite 3.x 已支持 BM25 Function
与 hybrid_search；建库与查询共用 app.domains.genshin.rag.embeddings。

连接按 (MILVUS_URI, MILVUS_TOKEN) 签名缓存，reload_client() 可清缓存并重连；
active_collection 存在工程内 JSON 指针中，全量更新写入新 collection 后切换指针。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from typing import Any

from app.domains.genshin.config import (
    CANDIDATE_K,
    COLLECTION_NAME,
    DB_DIR,
    EMBEDDING_DIM,
    EMBEDDING_MODEL,
    HYBRID_ENABLED,
    INGEST_STATE_PATH,
    MILVUS_TOKEN,
    MILVUS_URI,
    RERANK_ENABLED,
    RERANK_MODEL,
    RRF_K,
    SCHEMA_VERSION,
    TOP_K,
)

# pymilvus 导入时会读取 MILVUS_URI 环境变量；本地路径由本模块显式传入 MilvusClient，
# 若环境变量是本地路径先从进程中移除，避免 pymilvus 按远程 URI 格式解析报错。
if os.getenv("MILVUS_URI") and "://" not in os.getenv("MILVUS_URI", ""):
    os.environ.pop("MILVUS_URI", None)

from pymilvus import AnnSearchRequest, DataType, Function, FunctionType, MilvusClient, RRFRanker

ACTIVE_COLLECTION_PATH = DB_DIR / "active_collection.json"
COLLECTION_NAME_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")

_client_cache: dict[tuple[str, str], MilvusClient] = {}
_client_lock = threading.Lock()

OUTPUT_FIELDS = ["content", "source", "page", "doc_type", "chunk_index"]
REQUIRED_FIELDS = {
    "id",
    "content",
    "dense",
    "sparse",
    "source",
    "page",
    "doc_type",
    "chunk_index",
}
MAX_CONTENT_LENGTH = 4096


def _validate_collection_name(name: str) -> str:
    value = str(name).strip()
    if not COLLECTION_NAME_PATTERN.fullmatch(value):
        raise ValueError(f"collection 名称不合法：{name!r}")
    return value


def get_active_collection() -> str:
    """读取运行时活跃 collection；文件缺失或损坏时回退到配置名。"""
    if ACTIVE_COLLECTION_PATH.is_file():
        try:
            data = json.loads(ACTIVE_COLLECTION_PATH.read_text(encoding="utf-8"))
            name = data.get("active_collection") or data.get("collection")
            if name:
                return _validate_collection_name(str(name))
        except (OSError, ValueError):
            pass
    return _validate_collection_name(COLLECTION_NAME)


def set_active_collection(name: str) -> str:
    """切换活跃 collection；调用方负责在成功后触发 reload_client()。"""
    value = _validate_collection_name(name)
    ACTIVE_COLLECTION_PATH.parent.mkdir(parents=True, exist_ok=True)
    ACTIVE_COLLECTION_PATH.write_text(
        json.dumps({"active_collection": value}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return value


def _connection_signature() -> tuple[str, str]:
    return MILVUS_URI, MILVUS_TOKEN


def _get_raw_client() -> MilvusClient:
    signature = _connection_signature()
    with _client_lock:
        client = _client_cache.get(signature)
        if client is None:
            kwargs: dict[str, Any] = {"uri": MILVUS_URI}
            if MILVUS_TOKEN:
                kwargs["token"] = MILVUS_TOKEN
            client = MilvusClient(**kwargs)
            _client_cache[signature] = client
        return client


def reload_client() -> None:
    """连接配置或 active collection 变化后调用：清连接缓存与检索缓存。"""
    with _client_lock:
        _client_cache.clear()
    try:
        from app.domains.genshin.rag.retriever import clear_cache

        clear_cache()
    except Exception:  # 检索模块不可用时仍允许连接重载
        pass


def ensure_collection(client: MilvusClient | None = None, collection_name: str | None = None) -> None:
    name = collection_name or get_active_collection()
    client = client or _get_raw_client()
    if client.has_collection(collection_name=name):
        info = client.describe_collection(collection_name=name)
        fields = {field.get("name") for field in info.get("fields", [])}
        missing = REQUIRED_FIELDS - fields
        if missing:
            raise RuntimeError(
                f"collection {name} 结构不匹配（缺少字段 {sorted(missing)}），"
                "请使用 --mode full 重建"
            )
        return

    schema = client.create_schema(auto_id=False)
    schema.add_field(field_name="id", datatype=DataType.VARCHAR, max_length=64, is_primary=True)
    schema.add_field(
        field_name="content",
        datatype=DataType.VARCHAR,
        max_length=MAX_CONTENT_LENGTH,
        enable_analyzer=True,
        analyzer_params={"type": "jieba"},
    )
    schema.add_field(field_name="dense", datatype=DataType.FLOAT_VECTOR, dim=EMBEDDING_DIM)
    schema.add_field(field_name="sparse", datatype=DataType.SPARSE_FLOAT_VECTOR)
    schema.add_field(field_name="source", datatype=DataType.VARCHAR, max_length=256)
    schema.add_field(field_name="page", datatype=DataType.INT32)
    schema.add_field(field_name="doc_type", datatype=DataType.VARCHAR, max_length=32)
    schema.add_field(field_name="chunk_index", datatype=DataType.INT32)
    schema.add_function(
        Function(
            name="bm25",
            input_field_names=["content"],
            output_field_names=["sparse"],
            function_type=FunctionType.BM25,
        )
    )

    index_params = client.prepare_index_params()
    index_params.add_index(field_name="dense", index_type="AUTOINDEX", metric_type="COSINE")
    index_params.add_index(
        field_name="sparse", index_type="SPARSE_INVERTED_INDEX", metric_type="BM25"
    )
    client.create_collection(
        collection_name=name,
        schema=schema,
        index_params=index_params,
    )


def get_client(collection_name: str | None = None) -> MilvusClient:
    client = _get_raw_client()
    ensure_collection(client, collection_name)
    return client


def drop_collection(collection_name: str | None = None) -> bool:
    """重建时删除目标 collection；返回是否实际删除。"""
    name = collection_name or get_active_collection()
    client = _get_raw_client()
    if client.has_collection(collection_name=name):
        client.drop_collection(collection_name=name)
        return True
    return False


def make_chunk_id(chunk_or_key: dict | str) -> str:
    """切块稳定标识的 SHA-256，作为 Milvus 主键，保证 upsert 幂等。"""
    if isinstance(chunk_or_key, dict):
        key = chunk_or_key.get("id", chunk_or_key.get("content", ""))
    else:
        key = chunk_or_key
    return hashlib.sha256(str(key).encode("utf-8")).hexdigest()


def upsert_chunks(
    chunks: list[dict],
    vectors: list[list[float]],
    collection_name: str | None = None,
) -> int:
    if not chunks:
        return 0
    if len(chunks) != len(vectors):
        raise ValueError(f"chunks 与 vectors 数量不一致: {len(chunks)} != {len(vectors)}")
    name = collection_name or get_active_collection()
    client = get_client(name)
    rows = []
    for chunk, vector in zip(chunks, vectors, strict=True):
        content = str(chunk.get("content", ""))
        if len(content) > MAX_CONTENT_LENGTH:
            raise ValueError(f"chunk 内容超过 {MAX_CONTENT_LENGTH} 字符上限")
        rows.append({
            "id": make_chunk_id(chunk),
            "content": content,
            "dense": vector,
            "source": str(chunk.get("source", ""))[:256],
            "page": int(chunk.get("page", 0) or 0),
            "doc_type": str(chunk.get("doc_type", "pdf"))[:32],
            "chunk_index": int(chunk.get("chunk_index", 0) or 0),
        })
    result = client.upsert(collection_name=name, data=rows)
    client.flush(collection_name=name)
    return int(result.get("upsert_count", len(rows)))


def delete_by_ids(ids: list[str], collection_name: str | None = None) -> int:
    """按主键删除旧向量，避免素材变更后残留；不使用 filter 表达式。"""
    if not ids:
        return 0
    name = collection_name or get_active_collection()
    client = get_client(name)
    client.delete(collection_name=name, ids=list(ids))
    client.flush(collection_name=name)
    return len(ids)


def search(
    query_vector: list[float],
    query_text: str = "",
    limit: int = TOP_K,
    candidates: int = CANDIDATE_K,
    hybrid: bool | None = None,
    collection_name: str | None = None,
) -> list[dict]:
    """dense + BM25 混合召回（RRF 融合）；关闭混合或查询为空时退化为 dense。"""
    name = collection_name or get_active_collection()
    client = get_client(name)
    client.load_collection(collection_name=name)
    use_hybrid = (HYBRID_ENABLED if hybrid is None else hybrid) and bool(query_text.strip())
    if use_hybrid:
        dense_req = AnnSearchRequest(
            data=[query_vector], anns_field="dense", param={}, limit=max(candidates, limit)
        )
        sparse_req = AnnSearchRequest(
            data=[query_text], anns_field="sparse", param={}, limit=max(candidates, limit)
        )
        results = client.hybrid_search(
            collection_name=name,
            reqs=[dense_req, sparse_req],
            ranker=RRFRanker(k=RRF_K),
            limit=limit,
            output_fields=OUTPUT_FIELDS,
        )
    else:
        results = client.search(
            collection_name=name,
            data=[query_vector],
            anns_field="dense",
            limit=limit,
            output_fields=OUTPUT_FIELDS,
        )
    hits = results[0] if results else []
    output = []
    for hit in hits:
        entity = dict(hit.get("entity") or {})
        entity.setdefault("id", hit.get("id"))
        if "score" in hit:
            entity["score"] = hit.get("score")
        elif "distance" in hit:
            entity["score"] = hit.get("distance")
        output.append(entity)
    return output


def _load_ingest_state() -> dict:
    if not INGEST_STATE_PATH.exists():
        return {}
    try:
        return json.loads(INGEST_STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def get_status() -> dict:
    """供 /api/v1/rag/status 使用；不触发任何 OCR 或建库。"""
    active = get_active_collection()
    status: dict[str, Any] = {
        "collection": active,
        "configured_collection": COLLECTION_NAME,
        "active_collection": active,
        "schema_version": SCHEMA_VERSION,
        "embedding_model": EMBEDDING_MODEL,
        "hybrid_enabled": HYBRID_ENABLED,
        "sparse_enabled": False,
        "rerank_enabled": RERANK_ENABLED,
        "rerank_model": RERANK_MODEL,
        "exists": False,
        "count": 0,
        "sources": [],
    }
    try:
        client = _get_raw_client()
        status["exists"] = client.has_collection(collection_name=active)
        if status["exists"]:
            info = client.describe_collection(collection_name=active)
            fields = {field.get("name") for field in info.get("fields", [])}
            status["sparse_enabled"] = "sparse" in fields
            # Milvus Lite 下未加载的 collection 统计恒为 0，需先 load 再读真实条数。
            client.load_collection(collection_name=active)
            stats = client.get_collection_stats(collection_name=active)
            status["count"] = stats.get("row_count", 0)
    except Exception as exc:  # 向量库不可用时返回可用信息，不让接口 500
        status["error"] = str(exc)
        return status

    state = _load_ingest_state()
    sources = []
    for name, info in (state.get("sources") or {}).items():
        parts = info.get("parts") or {}
        if parts:
            chunks = sum(len(part.get("chunk_ids") or []) for part in parts.values())
            indexed = all(bool(part.get("indexed")) for part in parts.values())
        else:
            chunks = len(info.get("chunk_ids") or [])
            indexed = bool(info.get("indexed"))
        sources.append({
            "source": name,
            "kind": info.get("kind", ""),
            "doc_type": info.get("doc_type", ""),
            "chunks": chunks,
            "sha256": str(info.get("sha256") or info.get("fingerprint") or "")[:12],
            "indexed": indexed,
        })
    status["sources"] = sorted(sources, key=lambda item: item["source"])
    return status


__all__ = [
    "ACTIVE_COLLECTION_PATH",
    "delete_by_ids",
    "drop_collection",
    "ensure_collection",
    "get_active_collection",
    "get_client",
    "get_status",
    "make_chunk_id",
    "reload_client",
    "search",
    "set_active_collection",
    "upsert_chunks",
]
