"""考据领域（genshin）的专属配置。

RAG 通用引擎与 profile 注册在 app/rag/config.py；本模块把 genshin profile
的 RAG 路径/版本/检索参数再导出为旧常量名，兼容既有领域代码与环境变量。
领域自有模型调用参数（MODEL_*）与视觉模型仍留在这里。
"""

from __future__ import annotations

import os

from app.core.config import (
    _env_nonneg_int,
    _env_positive_float,
)
from app.rag.config import default_profile

_profile = default_profile()

# RAG 路径与版本：来自 genshin profile（兼容 GENSHIN_* 环境变量）
ASSETS_DIR = _profile.assets_dir
DB_DIR = _profile.db_dir
CACHE_DIR = _profile.cache_dir
TMP_DIR = _profile.tmp_dir
INGEST_STATE_PATH = _profile.state_path
MANIFEST_PATH = _profile.manifest_path

# Milvus 与检索参数
MILVUS_URI = _profile.milvus_uri
MILVUS_TOKEN = _profile.milvus_token
EMBEDDING_MODEL = _profile.embedding_model
EMBEDDING_DIM = _profile.embedding_dim
HYBRID_ENABLED = _profile.hybrid_enabled
RRF_K = _profile.rrf_k
CANDIDATE_K = _profile.candidate_k
FUSED_K = _profile.fused_k
TOP_K = _profile.top_k
RERANK_ENABLED = _profile.rerank_enabled
RERANK_MODEL = _profile.rerank_model
RERANK_URL = _profile.rerank_url
RERANK_TIMEOUT = _profile.rerank_timeout
RETRIEVAL_CACHE_ENABLED = _profile.retrieval_cache_enabled
RETRIEVAL_CACHE_TTL = _profile.retrieval_cache_ttl
RETRIEVAL_CACHE_MAXSIZE = _profile.retrieval_cache_maxsize
PDF_PART_PAGES = _profile.pdf_part_pages
PDF_PART_BYTES = _profile.pdf_part_bytes

SCHEMA_VERSION = _profile.schema_version
COLLECTION_NAME = _profile.collection
ONLINE_UPDATE_ENABLED = _profile.online_update_enabled
ONLINE_UPDATE_USERS = set(_profile.online_update_users)
ADAPTER_MODULES = list(_profile.adapter_modules)

# 考据域离线图片解析模型。
VISION_MODEL = _profile.vision_model

# 考据模式模型调用参数。
MODEL_TIMEOUT = _env_positive_float("GENSHIN_MODEL_TIMEOUT", default=60.0)
MODEL_MAX_RETRIES = _env_nonneg_int("GENSHIN_MODEL_MAX_RETRIES", default=1)


def _env_optional_float(name: str) -> float | None:
    value = (os.getenv(name) or "").strip()
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _env_optional_int(name: str) -> int | None:
    value = (os.getenv(name) or "").strip()
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        return None


MODEL_TEMPERATURE = _env_optional_float("GENSHIN_MODEL_TEMPERATURE")
MODEL_MAX_TOKENS = _env_optional_int("GENSHIN_MODEL_MAX_TOKENS")
