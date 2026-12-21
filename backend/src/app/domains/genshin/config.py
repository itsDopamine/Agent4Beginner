"""考据领域（genshin）的专属配置。
MILVUS_URI 是通用环境变量，但默认路径由各 RAG 域自己决定。
RAG 数据放在 src/data/genshin_lore（纯 ASCII 路径，FAISS 要求）。
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from app.core.config import BACKEND_ROOT  # 导入即加载 backend/.env

GENSHIN_DIR = Path(__file__).resolve().parents[0]  # backend/src/app/domains/genshin
PROJECT_ROOT = BACKEND_ROOT                        # backend/

ASSETS_DIR = GENSHIN_DIR / "assets"
DB_DIR = PROJECT_ROOT / "src" / "data" / "genshin_lore"
CACHE_DIR = DB_DIR / "ingest_cache"
TMP_DIR = DB_DIR / "tmp"
INGEST_STATE_PATH = DB_DIR / "ingest_state.json"

DB_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR.mkdir(parents=True, exist_ok=True)
TMP_DIR.mkdir(parents=True, exist_ok=True)

# jieba 等库默认写系统临时目录，这里重定向到工程内，避免写 C 盘。
os.environ["TMP"] = str(TMP_DIR)
os.environ["TEMP"] = str(TMP_DIR)
tempfile.tempdir = str(TMP_DIR)

# Milvus Lite 默认落在工程内的 db 目录；配置 MILVUS_URI 后可切到 Standalone。
MILVUS_URI = os.getenv("MILVUS_URI") or str(DB_DIR / "milvus.db")
MILVUS_TOKEN = os.getenv("MILVUS_TOKEN") or ""
if "://" not in MILVUS_URI:
    Path(MILVUS_URI).parent.mkdir(parents=True, exist_ok=True)


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _default_rerank_url() -> str:
    base = (os.getenv("DASHSCOPE_BASE_URL") or "").strip()
    if not base:
        return ""
    parts = urlsplit(base)
    if not parts.scheme or not parts.netloc:
        return ""
    return f"{parts.scheme}://{parts.netloc}/compatible-api/v1/reranks"


EMBEDDING_MODEL = os.getenv("RAG_EMBEDDING_MODEL") or "text-embedding-v4"
EMBEDDING_DIM = int(os.getenv("RAG_EMBEDDING_DIM", "1024"))
HYBRID_ENABLED = _env_bool("RAG_HYBRID_ENABLED", True)
RRF_K = int(os.getenv("RAG_RRF_K", "60"))
CANDIDATE_K = int(os.getenv("RAG_CANDIDATE_K", "15"))
FUSED_K = int(os.getenv("RAG_FUSED_K", "10"))
TOP_K = int(os.getenv("RAG_TOP_K", "6"))
RERANK_ENABLED = _env_bool("RAG_RERANK_ENABLED", True)
RERANK_MODEL = os.getenv("RAG_RERANK_MODEL") or "qwen3-rerank"
RERANK_URL = os.getenv("RAG_RERANK_URL") or _default_rerank_url()
RERANK_TIMEOUT = float(os.getenv("RAG_RERANK_TIMEOUT", "10"))
RETRIEVAL_CACHE_ENABLED = _env_bool("RAG_RETRIEVAL_CACHE_ENABLED", True)
RETRIEVAL_CACHE_TTL = max(0.0, float(os.getenv("RAG_RETRIEVAL_CACHE_TTL", "1800")))
RETRIEVAL_CACHE_MAXSIZE = max(0, int(os.getenv("RAG_RETRIEVAL_CACHE_MAXSIZE", "256")))
PDF_PART_PAGES = min(200, max(1, int(os.getenv("RAG_PDF_PART_PAGES", "200"))))
PDF_PART_BYTES = int(os.getenv("RAG_PDF_PART_BYTES", str(200 * 1024 * 1024)))

# collection：dense + BM25 sparse；schema 变化需新建 collection。
SCHEMA_VERSION = 2
COLLECTION_NAME = os.getenv("GENSHIN_COLLECTION") or "genshin_lore"

# 考据域离线图片解析模型。
VISION_MODEL = os.getenv("GENSHIN_VISION_MODEL") or os.getenv("QWEN_OMNI_MODEL")

# 考据模式模型调用参数。
MODEL_TIMEOUT = max(1.0, float(os.getenv("GENSHIN_MODEL_TIMEOUT", "60")))
MODEL_MAX_RETRIES = max(0, int(os.getenv("GENSHIN_MODEL_MAX_RETRIES", "1")))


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
