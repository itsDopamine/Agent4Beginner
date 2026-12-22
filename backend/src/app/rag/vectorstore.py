"""Milvus 向量库封装（collection v2，支持多 profile 与运行时热切换）。

schema 同时包含 dense（稠密向量）与 BM25 Function 生成的 sparse（稀疏向量），
检索走 dense + BM25 混合召回 + RRF 融合。连接按 profile 的
(MILVUS_URI, MILVUS_TOKEN) 签名缓存；active_collection JSON 指针按 profile
的 db_dir 隔离，全量写入新 collection 后切换指针。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from typing import Any

from app.rag.config import RagProfile, default_profile

# pymilvus 导入时会读取 MILVUS_URI 环境变量；本地路径由本模块显式传入 MilvusClient，
# 若环境变量是本地路径先从进程中移除，避免 pymilvus 按远程 URI 格式解析报错。
if os.getenv("MILVUS_URI") and "://" not in os.getenv("MILVUS_URI", ""):
    os.environ.pop("MILVUS_URI", None)

from pymilvus import AnnSearchRequest, DataType, Function, FunctionType, MilvusClient, RRFRanker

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


def get_active_collection(profile: RagProfile | None = None) -> str:
    """读取 profile 的活跃 collection；文件缺失或损坏时回退到配置名。"""
    p = profile or default_profile()
    path = p.active_collection_path
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            name = data.get("active_collection") or data.get("collection")
            if name:
                return _validate_collection_name(str(name))
        except (OSError, ValueError):
            pass
    return _validate_collection_name(p.collection)


def set_active_collection(name: str, profile: RagProfile | None = None) -> str:
    """切换 profile 的活跃 collection；调用方负责成功后触发 reload_client()。"""
    p = profile or default_profile()
    value = _validate_collection_name(name)
    path = p.active_collection_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"active_collection": value}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return value


def _get_raw_client(profile: RagProfile | None = None) -> MilvusClient:
    p = profile or default_profile()
    signature = (p.milvus_uri, p.milvus_token)
    with _client_lock:
        client = _client_cache.get(signature)
        if client is None:
            kwargs: dict[str, Any] = {"uri": p.milvus_uri}
            if p.milvus_token:
                kwargs["token"] = p.milvus_token
            client = MilvusClient(**kwargs)
            _client_cache[signature] = client
        return client


def reload_client(profile: RagProfile | None = None) -> None:
    """连接配置或 active collection 变化后调用：清连接缓存与检索缓存。"""
    with _client_lock:
        if profile is None:
            _client_cache.clear()
        else:
            _client_cache.pop((profile.milvus_uri, profile.milvus_token), None)
    try:
        from app.rag.retriever import clear_cache

        clear_cache(profile)
    except Exception:  # 检索模块不可用时仍允许连接重载
        pass


def ensure_collection(
    client: MilvusClient | None = None,
    collection_name: str | None = None,
    profile: RagProfile | None = None,
) -> None:
    p = profile or default_profile()
    name = collection_name or get_active_collection(p)
    client = client or _get_raw_client(p)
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
    schema.add_field(field_name="dense", datatype=DataType.FLOAT_VECTOR, dim=p.embedding_dim)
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


def get_client(
    collection_name: str | None = None,
    profile: RagProfile | None = None,
) -> MilvusClient:
    p = profile or default_profile()
    client = _get_raw_client(p)
    ensure_collection(client, collection_name, p)
    return client


def drop_collection(
    collection_name: str | None = None,
    profile: RagProfile | None = None,
) -> bool:
    """重建时删除目标 collection；返回是否实际删除。"""
    p = profile or default_profile()
    name = collection_name or get_active_collection(p)
    client = _get_raw_client(p)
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
    profile: RagProfile | None = None,
) -> int:
    if not chunks:
        return 0
    if len(chunks) != len(vectors):
        raise ValueError(f"chunks 与 vectors 数量不一致: {len(chunks)} != {len(vectors)}")
    p = profile or default_profile()
    name = collection_name or get_active_collection(p)
    client = get_client(name, p)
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


def delete_by_ids(
    ids: list[str],
    collection_name: str | None = None,
    profile: RagProfile | None = None,
) -> int:
    """按主键删除旧向量，避免素材变更后残留；不使用 filter 表达式。"""
    if not ids:
        return 0
    p = profile or default_profile()
    name = collection_name or get_active_collection(p)
    client = get_client(name, p)
    client.delete(collection_name=name, ids=list(ids))
    client.flush(collection_name=name)
    return len(ids)


def search(
    query_vector: list[float],
    query_text: str = "",
    limit: int | None = None,
    candidates: int | None = None,
    hybrid: bool | None = None,
    collection_name: str | None = None,
    profile: RagProfile | None = None,
) -> list[dict]:
    """dense + BM25 混合召回（RRF 融合）；关闭混合或查询为空时退化为 dense。"""
    p = profile or default_profile()
    top_k = p.top_k if limit is None else limit
    candidate_k = p.candidate_k if candidates is None else candidates
    name = collection_name or get_active_collection(p)
    client = get_client(name, p)
    client.load_collection(collection_name=name)
    use_hybrid = (p.hybrid_enabled if hybrid is None else hybrid) and bool(query_text.strip())
    if use_hybrid:
        dense_req = AnnSearchRequest(
            data=[query_vector], anns_field="dense", param={}, limit=max(candidate_k, top_k)
        )
        sparse_req = AnnSearchRequest(
            data=[query_text], anns_field="sparse", param={}, limit=max(candidate_k, top_k)
        )
        results = client.hybrid_search(
            collection_name=name,
            reqs=[dense_req, sparse_req],
            ranker=RRFRanker(k=p.rrf_k),
            limit=top_k,
            output_fields=OUTPUT_FIELDS,
        )
    else:
        results = client.search(
            collection_name=name,
            data=[query_vector],
            anns_field="dense",
            limit=top_k,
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


def _load_ingest_state(profile: RagProfile | None = None) -> dict:
    path = (profile or default_profile()).state_path
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def get_status(profile: RagProfile | None = None) -> dict:
    """供 /api/v1/rag/status 使用；不触发任何 OCR 或建库。"""
    p = profile or default_profile()
    active = get_active_collection(p)
    status: dict[str, Any] = {
        "rag_id": p.rag_id,
        "collection": active,
        "configured_collection": p.collection,
        "active_collection": active,
        "schema_version": p.schema_version,
        "embedding_model": p.embedding_model,
        "hybrid_enabled": p.hybrid_enabled,
        "sparse_enabled": False,
        "rerank_enabled": p.rerank_enabled,
        "rerank_model": p.rerank_model,
        "exists": False,
        "count": 0,
        "sources": [],
    }
    try:
        client = _get_raw_client(p)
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

    state = _load_ingest_state(p)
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
