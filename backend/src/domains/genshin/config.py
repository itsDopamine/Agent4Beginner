"""考据领域（genshin）的路径与环境配置。

后端命令仍需在 backend/ 下执行；这里从文件位置反推 backend/ 作为项目根，
并复用同一份 backend/.env（密钥不写进代码）。
RAG 数据放在 src/data/genshin_lore（纯 ASCII 路径，FAISS 要求）。
"""

import os
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

GENSHIN_DIR = Path(__file__).resolve().parents[0]         # backend/src/domains/genshin
PROJECT_ROOT = GENSHIN_DIR.parents[2]                     # backend/
ENV_PATH = PROJECT_ROOT / ".env"

load_dotenv(ENV_PATH)


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _default_rerank_url() -> str:
    """由百炼兼容模式域名推导 OpenAI 兼容重排端点。"""
    base = (os.getenv("DASHSCOPE_BASE_URL") or "").strip()
    if not base:
        return ""
    parts = urlsplit(base)
    if not parts.scheme or not parts.netloc:
        return ""
    return f"{parts.scheme}://{parts.netloc}/compatible-api/v1/reranks"


ASSETS_DIR = GENSHIN_DIR / "assets"
DB_DIR = PROJECT_ROOT / "src" / "data" / "genshin_lore"
CACHE_DIR = DB_DIR / "ingest_cache"
TMP_DIR = DB_DIR / "tmp"
# 历史源库已迁移并清理，此常量保留仅为兼容旧脚本引用；当前无代码使用。
CHAT_DB_PATH = PROJECT_ROOT / "src" / "data" / "legacy" / "genshin_chat.db"
INGEST_STATE_PATH = DB_DIR / "ingest_state.json"

DB_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR.mkdir(parents=True, exist_ok=True)
TMP_DIR.mkdir(parents=True, exist_ok=True)

# jieba（Milvus Lite 中文分词）等库默认写系统临时目录，这里统一重定向到工程内，避免写 C 盘。
os.environ["TMP"] = str(TMP_DIR)
os.environ["TEMP"] = str(TMP_DIR)
tempfile.tempdir = str(TMP_DIR)

# Milvus Lite 默认落在工程内的 db 目录，数据随工程走、不写用户目录；配置 MILVUS_URI 后可切到 Standalone。
# 注意：Windows 上 FAISS 无法处理中文路径，工程路径需保持纯 ASCII（如 f:/tmp/Agent0）。
MILVUS_URI = os.getenv("MILVUS_URI") or str(DB_DIR / "milvus.db")
MILVUS_TOKEN = os.getenv("MILVUS_TOKEN") or ""
if "://" not in MILVUS_URI:
    Path(MILVUS_URI).parent.mkdir(parents=True, exist_ok=True)

# collection v2：dense + BM25 sparse；schema 变化需新建 collection（Milvus Lite 不支持修改 schema）。
SCHEMA_VERSION = 2
COLLECTION_NAME = os.getenv("GENSHIN_COLLECTION") or "genshin_lore_v2"

# 建库与查询必须用同一个 embedding 模型；换模型要新建 collection。
# 模型必须来自有效免费额度来源列表（见 idoc/模型列表.json）。
EMBEDDING_MODEL = os.getenv("GENSHIN_EMBEDDING_MODEL") or "text-embedding-v4"
EMBEDDING_DIM = int(os.getenv("GENSHIN_EMBEDDING_DIM", "1024"))

# 在线检索参数
HYBRID_ENABLED = _env_bool("GENSHIN_HYBRID_ENABLED", True)
RRF_K = int(os.getenv("GENSHIN_RRF_K", "60"))
CANDIDATE_K = int(os.getenv("GENSHIN_CANDIDATE_K", "15"))
FUSED_K = int(os.getenv("GENSHIN_FUSED_K", "10"))
TOP_K = int(os.getenv("GENSHIN_TOP_K", "6"))

# 重排：qwen3-rerank 在有效免费额度来源列表中；接口失败/超时自动降级为 RRF。
RERANK_ENABLED = _env_bool("GENSHIN_RERANK_ENABLED", True)
RERANK_MODEL = os.getenv("GENSHIN_RERANK_MODEL") or "qwen3-rerank"
RERANK_URL = os.getenv("GENSHIN_RERANK_URL") or _default_rerank_url()
RERANK_TIMEOUT = float(os.getenv("GENSHIN_RERANK_TIMEOUT", "10"))

# 离线解析：MinerU 精准解析 API 单文件官方上限 200MB / 200 页，分卷页数不得超过 200。
PARSE_TIER = os.getenv("GENSHIN_PARSE_TIER") or "standard"
PARSE_OCR_MODE = os.getenv("GENSHIN_PARSE_OCR_MODE") or "ocr"
PDF_PART_PAGES = min(200, max(1, int(os.getenv("GENSHIN_PDF_PART_PAGES", "200"))))
PDF_PART_BYTES = int(os.getenv("GENSHIN_PDF_PART_BYTES", str(200 * 1024 * 1024)))

# 对话/视觉模型同样来自有效免费额度来源列表
VISION_MODEL = os.getenv("GENSHIN_VISION_MODEL") or os.getenv("QWEN_OMNI_MODEL")
DEFAULT_MODEL = (
    os.getenv("GENSHIN_DEFAULT_MODEL")
    or os.getenv("QWEN4_MAX_MODEL")
    or os.getenv("QWEN_OMNI_MODEL")
)

# 上下文管理：只压缩每次发给模型的请求，checkpoint 仍保留完整历史供前端回放。
HISTORY_MAX_TURNS = max(0, int(os.getenv("GENSHIN_HISTORY_MAX_TURNS", "4")))
HISTORY_ANSWER_MAX_CHARS = max(0, int(os.getenv("GENSHIN_HISTORY_ANSWER_MAX_CHARS", "1200")))
HISTORY_DIGEST_MAX_CHARS = max(0, int(os.getenv("GENSHIN_HISTORY_DIGEST_MAX_CHARS", "1000")))
RETRIEVE_RESULT_MAX_CHARS = max(0, int(os.getenv("GENSHIN_RETRIEVE_RESULT_MAX_CHARS", "5000")))
WEB_SEARCH_MAX_CHARS = max(0, int(os.getenv("GENSHIN_WEB_SEARCH_MAX_CHARS", "2000")))
CURRENT_TURN_TOOL_BUDGET_CHARS = max(
    0, int(os.getenv("GENSHIN_CURRENT_TURN_TOOL_BUDGET_CHARS", "10000"))
)

# 模型调用链路：显式超时/重试、单轮调用上限、流式兜底超时与模型列表缓存。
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
MAX_TOOL_CALLS_PER_TURN = max(0, int(os.getenv("GENSHIN_MAX_TOOL_CALLS_PER_TURN", "4")))
MAX_MODEL_CALLS_PER_TURN = max(0, int(os.getenv("GENSHIN_MAX_MODEL_CALLS_PER_TURN", "6")))
STREAM_TIMEOUT = max(1.0, float(os.getenv("GENSHIN_STREAM_TIMEOUT", "180")))
MODELS_CACHE_TTL = max(0.0, float(os.getenv("GENSHIN_MODELS_CACHE_TTL", "300")))
MODELS_EXCLUDE = {
    name.strip().lower()
    for name in (os.getenv("GENSHIN_MODELS_EXCLUDE") or "qwen-mt-flash,decision-model").split(",")
    if name.strip()
}

# 会话内滚动摘要（LLM 增量摘要 + 近期原文混合）。
SUMMARY_ENABLED = _env_bool("GENSHIN_SUMMARY_ENABLED", True)
SUMMARY_MODEL = (os.getenv("GENSHIN_SUMMARY_MODEL") or "").strip()
SUMMARY_MAX_CHARS = max(200, int(os.getenv("GENSHIN_SUMMARY_MAX_CHARS", "1000")))
SUMMARY_MAX_TOKENS = max(128, int(os.getenv("GENSHIN_SUMMARY_MAX_TOKENS", "800")))
SUMMARY_TIMEOUT = max(1.0, float(os.getenv("GENSHIN_SUMMARY_TIMEOUT", "30")))

# 在线检索缓存：hit 结果进程内 TTL+LRU 共享；0 关闭。
RETRIEVAL_CACHE_ENABLED = _env_bool("GENSHIN_RETRIEVAL_CACHE_ENABLED", True)
RETRIEVAL_CACHE_TTL = max(0.0, float(os.getenv("GENSHIN_RETRIEVAL_CACHE_TTL", "1800")))
RETRIEVAL_CACHE_MAXSIZE = max(0, int(os.getenv("GENSHIN_RETRIEVAL_CACHE_MAXSIZE", "256")))
