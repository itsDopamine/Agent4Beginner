"""考据领域（genshin）的专属配置。

MILVUS_URI 是通用环境变量，但默认路径由各 RAG 域自己决定。
素材、索引与清单路径均支持环境变量覆盖，默认仍落在 src/data/genshin_lore，
与既有数据完全兼容，不因素材位置调整而改动代码。
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from app.core.config import (  # 导入即加载 backend/.env
    BACKEND_ROOT,
    _env_nonneg_float,
    _env_nonneg_int,
    _env_positive_float,
    _env_positive_int,
)

GENSHIN_DIR = Path(__file__).resolve().parents[0]  # backend/src/app/domains/genshin
PROJECT_ROOT = BACKEND_ROOT                        # backend/


def _env_csv(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_path(name: str, default: Path) -> Path:
    """路径配置：相对路径以 backend/ 为基准，绝对路径原样使用。"""
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    path = Path(raw).expanduser()
    return path if path.is_absolute() else (BACKEND_ROOT / path)


ASSETS_DIR = _env_path("GENSHIN_ASSETS_DIR", GENSHIN_DIR / "assets")
DB_DIR = _env_path("GENSHIN_DB_DIR", PROJECT_ROOT / "src" / "data" / "genshin_lore")
CACHE_DIR = _env_path("GENSHIN_RAG_CACHE_DIR", DB_DIR / "ingest_cache")
TMP_DIR = _env_path("GENSHIN_RAG_TMP_DIR", DB_DIR / "tmp")
INGEST_STATE_PATH = _env_path("GENSHIN_RAG_STATE", DB_DIR / "ingest_state.json")
MANIFEST_PATH = _env_path("GENSHIN_RAG_MANIFEST", DB_DIR / "manifest.json")

for _dir in (DB_DIR, CACHE_DIR, TMP_DIR, ASSETS_DIR, INGEST_STATE_PATH.parent, MANIFEST_PATH.parent):
    _dir.mkdir(parents=True, exist_ok=True)

# jieba 等库默认写系统临时目录，这里重定向到工程内，避免写 C 盘。
os.environ["TMP"] = str(TMP_DIR)
os.environ["TEMP"] = str(TMP_DIR)
tempfile.tempdir = str(TMP_DIR)

# Milvus Lite 默认落在工程内的 db 目录；配置 MILVUS_URI 后可切到 Standalone。
MILVUS_URI = os.getenv("MILVUS_URI") or str(DB_DIR / "milvus.db")
MILVUS_TOKEN = os.getenv("MILVUS_TOKEN") or ""
if "://" not in MILVUS_URI:
    Path(MILVUS_URI).parent.mkdir(parents=True, exist_ok=True)


def _default_rerank_url() -> str:
    base = (os.getenv("DASHSCOPE_BASE_URL") or "").strip()
    if not base:
        return ""
    parts = urlsplit(base)
    if not parts.scheme or not parts.netloc:
        return ""
    return f"{parts.scheme}://{parts.netloc}/compatible-api/v1/reranks"


EMBEDDING_MODEL = os.getenv("RAG_EMBEDDING_MODEL") or "text-embedding-v4"
# 数值配置统一走 app.core.config 的安全解析：环境变量写错时回退默认值，
# 而不是让 import 直接崩掉（裸 int()/float() 会抛 ValueError）。
EMBEDDING_DIM = _env_positive_int("RAG_EMBEDDING_DIM", default=1024)
HYBRID_ENABLED = _env_bool("RAG_HYBRID_ENABLED", True)
RRF_K = _env_positive_int("RAG_RRF_K", default=60)
CANDIDATE_K = _env_positive_int("RAG_CANDIDATE_K", default=15)
FUSED_K = _env_positive_int("RAG_FUSED_K", default=10)
TOP_K = _env_positive_int("RAG_TOP_K", default=6)
RERANK_ENABLED = _env_bool("RAG_RERANK_ENABLED", True)
RERANK_MODEL = os.getenv("RAG_RERANK_MODEL") or "qwen3-rerank"
RERANK_URL = os.getenv("RAG_RERANK_URL") or _default_rerank_url()
RERANK_TIMEOUT = _env_positive_float("RAG_RERANK_TIMEOUT", default=10.0)
RETRIEVAL_CACHE_ENABLED = _env_bool("RAG_RETRIEVAL_CACHE_ENABLED", True)
RETRIEVAL_CACHE_TTL = _env_nonneg_float("RAG_RETRIEVAL_CACHE_TTL", default=1800.0)
RETRIEVAL_CACHE_MAXSIZE = _env_nonneg_int("RAG_RETRIEVAL_CACHE_MAXSIZE", default=256)
PDF_PART_PAGES = min(200, _env_positive_int("RAG_PDF_PART_PAGES", default=200))
PDF_PART_BYTES = _env_positive_int(
    "RAG_PDF_PART_BYTES", default=200 * 1024 * 1024
)

# collection：dense + BM25 sparse；schema 变化需新建 collection。
# 版本外置，升级时改环境变量即可触发索引失效，无需改代码。
SCHEMA_VERSION = _env_positive_int("GENSHIN_RAG_SCHEMA_VERSION", default=2)
COLLECTION_NAME = os.getenv("GENSHIN_COLLECTION") or "genshin_lore"

# 在线更新预留（默认关闭；当前仍以离线 CLI 入库为主）。
# 开启后 /api/v1/rag/update 与 /api/v1/rag/reload 需登录且命中白名单。
ONLINE_UPDATE_ENABLED = _env_bool("GENSHIN_RAG_ONLINE_UPDATE", False)
ONLINE_UPDATE_USERS = set(_env_csv("GENSHIN_RAG_UPDATE_USERS"))
# 外部适配器模块入口（逗号分隔的 Python 模块路径，模块暴露 ADAPTERS 或 register()）。
ADAPTER_MODULES = _env_csv("GENSHIN_RAG_ADAPTER_MODULES")

# 考据域离线图片解析模型。
VISION_MODEL = os.getenv("GENSHIN_VISION_MODEL") or os.getenv("QWEN_OMNI_MODEL")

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
