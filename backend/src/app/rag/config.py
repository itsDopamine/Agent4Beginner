"""RAG 基础能力配置：RagProfile 与多实例注册表。

通用参数用 RAG_*；每个知识库实例用 RAG_<ID>_* 覆盖；`genshin` 保留旧
GENSHIN_* 环境变量映射到同名 profile，确保既有数据路径、collection 与
ingest_state.json 零迁移。
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from app.core.config import (
    BACKEND_ROOT,
    _env_nonneg_float,
    _env_nonneg_int,
    _env_positive_float,
    _env_positive_int,
)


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


def _env_path_any(names: tuple[str, ...], default: Path) -> Path:
    for name in names:
        if (os.getenv(name) or "").strip():
            return _env_path(name, default)
    return default


def _env_bool_any(names: tuple[str, ...], default: bool) -> bool:
    for name in names:
        if os.getenv(name) is not None:
            return _env_bool(name, default)
    return default


def _env_csv_any(names: tuple[str, ...]) -> list[str]:
    for name in names:
        if (os.getenv(name) or "").strip():
            return _env_csv(name)
    return []


def _default_rerank_url() -> str:
    base = (os.getenv("DASHSCOPE_BASE_URL") or "").strip()
    if not base:
        return ""
    parts = urlsplit(base)
    if not parts.scheme or not parts.netloc:
        return ""
    return f"{parts.scheme}://{parts.netloc}/compatible-api/v1/reranks"


GENERIC_GRAPH_PROMPT = (
    "请完整提取图中所有实体节点及其关系，按「实体：关系 → 对象」逐行输出。"
    "不要总结、不要遗漏节点，不要添加图中没有的信息。"
)
GENSHIN_GRAPH_PROMPT = (
    "这是一张原神至冬/愚人众人物关系图。请完整提取图中所有人物节点及其关系，"
    "按「人物：与某某的关系（杀死/生育/效忠/收养/合作等）」逐行输出。"
    "每行形如：人物：关系 → 对象；不要总结、不要遗漏人物，不要添加图中没有的信息。"
)


@dataclass(frozen=True)
class RagProfile:
    """一个知识库实例的完整声明：离线入库与在线检索只认这份配置。"""

    rag_id: str
    assets_dir: Path
    db_dir: Path
    manifest_path: Path
    state_path: Path
    cache_dir: Path
    tmp_dir: Path
    collection: str
    milvus_uri: str
    milvus_token: str
    schema_version: int
    splitter_version: int
    parser_version: int
    parse_tier: str
    parse_ocr_mode: str
    pdf_part_pages: int
    pdf_part_bytes: int
    embedding_model: str
    embedding_dim: int
    hybrid_enabled: bool
    rrf_k: int
    candidate_k: int
    fused_k: int
    top_k: int
    rerank_enabled: bool
    rerank_model: str
    rerank_url: str
    rerank_timeout: float
    retrieval_cache_enabled: bool
    retrieval_cache_ttl: float
    retrieval_cache_maxsize: int
    vision_model: str
    graph_prompt: str
    online_update_enabled: bool
    online_update_users: frozenset[str]
    adapter_modules: tuple[str, ...]

    @property
    def active_collection_path(self) -> Path:
        return self.db_dir / "active_collection.json"

    @property
    def index_version(self) -> str:
        raw = (
            f"{self.splitter_version}:{self.embedding_model}:"
            f"{self.embedding_dim}:{self.schema_version}"
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def ensure_dirs(self) -> None:
        for path in (
            self.db_dir,
            self.cache_dir,
            self.tmp_dir,
            self.assets_dir,
            self.state_path.parent,
            self.manifest_path.parent,
        ):
            path.mkdir(parents=True, exist_ok=True)
        if "://" not in self.milvus_uri:
            Path(self.milvus_uri).parent.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(cls, rag_id: str, *, legacy_namespace: str | None = None) -> RagProfile:
        key = rag_id.strip().lower()
        if not key or not all(ch.isalnum() or ch in "_-" for ch in key):
            raise ValueError(f"rag_id 不合法：{rag_id!r}")
        prefix = legacy_namespace or f"RAG_{key.upper().replace('-', '_')}"

        domain_assets = BACKEND_ROOT / "src" / "app" / "domains" / key / "assets"
        default_db = BACKEND_ROOT / "src" / "data" / f"{key}_lore"
        db_dir = _env_path(f"{prefix}_DB_DIR", default_db)
        assets_dir = _env_path(f"{prefix}_ASSETS_DIR", domain_assets)
        cache_dir = _env_path_any(
            (f"{prefix}_RAG_CACHE_DIR", f"{prefix}_CACHE_DIR"), db_dir / "ingest_cache"
        )
        tmp_dir = _env_path_any(
            (f"{prefix}_RAG_TMP_DIR", f"{prefix}_TMP_DIR"), db_dir / "tmp"
        )
        state_path = _env_path_any(
            (f"{prefix}_RAG_STATE", f"{prefix}_STATE"), db_dir / "ingest_state.json"
        )
        manifest_path = _env_path_any(
            (f"{prefix}_RAG_MANIFEST", f"{prefix}_MANIFEST"), db_dir / "manifest.json"
        )

        milvus_uri = (
            os.getenv(f"{prefix}_MILVUS_URI")
            or os.getenv("MILVUS_URI")
            or str(db_dir / "milvus.db")
        )
        profile = cls(
            rag_id=key,
            assets_dir=assets_dir,
            db_dir=db_dir,
            manifest_path=manifest_path,
            state_path=state_path,
            cache_dir=cache_dir,
            tmp_dir=tmp_dir,
            collection=os.getenv(f"{prefix}_COLLECTION") or f"{key}_lore",
            milvus_uri=milvus_uri,
            milvus_token=os.getenv(f"{prefix}_MILVUS_TOKEN") or os.getenv("MILVUS_TOKEN") or "",
            schema_version=_env_positive_int(
                f"{prefix}_RAG_SCHEMA_VERSION",
                f"{prefix}_SCHEMA_VERSION",
                "RAG_SCHEMA_VERSION",
                default=2,
            ),
            splitter_version=_env_positive_int(
                f"{prefix}_RAG_SPLITTER_VERSION",
                f"{prefix}_SPLITTER_VERSION",
                "RAG_SPLITTER_VERSION",
                default=2,
            ),
            parser_version=_env_positive_int("RAG_PARSER_VERSION", default=2),
            parse_tier=os.getenv("MINERU_PARSE_TIER") or "standard",
            parse_ocr_mode=os.getenv("MINERU_PARSE_OCR_MODE") or "ocr",
            pdf_part_pages=min(200, _env_positive_int("RAG_PDF_PART_PAGES", default=200)),
            pdf_part_bytes=_env_positive_int(
                "RAG_PDF_PART_BYTES", default=200 * 1024 * 1024
            ),
            embedding_model=os.getenv("RAG_EMBEDDING_MODEL") or "text-embedding-v4",
            embedding_dim=_env_positive_int("RAG_EMBEDDING_DIM", default=1024),
            hybrid_enabled=_env_bool("RAG_HYBRID_ENABLED", True),
            rrf_k=_env_positive_int("RAG_RRF_K", default=60),
            candidate_k=_env_positive_int("RAG_CANDIDATE_K", default=15),
            fused_k=_env_positive_int("RAG_FUSED_K", default=10),
            top_k=_env_positive_int("RAG_TOP_K", default=6),
            rerank_enabled=_env_bool("RAG_RERANK_ENABLED", True),
            rerank_model=os.getenv("RAG_RERANK_MODEL") or "qwen3-rerank",
            rerank_url=os.getenv("RAG_RERANK_URL") or _default_rerank_url(),
            rerank_timeout=_env_positive_float("RAG_RERANK_TIMEOUT", default=10.0),
            retrieval_cache_enabled=_env_bool("RAG_RETRIEVAL_CACHE_ENABLED", True),
            retrieval_cache_ttl=_env_nonneg_float("RAG_RETRIEVAL_CACHE_TTL", default=1800.0),
            retrieval_cache_maxsize=_env_nonneg_int("RAG_RETRIEVAL_CACHE_MAXSIZE", default=256),
            vision_model=(
                os.getenv(f"{prefix}_VISION_MODEL")
                or (os.getenv("GENSHIN_VISION_MODEL") if legacy_namespace else None)
                or os.getenv("QWEN_OMNI_MODEL")
                or ""
            ),
            graph_prompt=os.getenv(f"{prefix}_GRAPH_PROMPT")
            or (GENSHIN_GRAPH_PROMPT if legacy_namespace else GENERIC_GRAPH_PROMPT),
            online_update_enabled=_env_bool_any(
                (f"{prefix}_RAG_ONLINE_UPDATE", f"{prefix}_ONLINE_UPDATE"), False
            ),
            online_update_users=frozenset(
                _env_csv_any((f"{prefix}_RAG_UPDATE_USERS", f"{prefix}_UPDATE_USERS"))
            ),
            adapter_modules=tuple(
                _env_csv_any((f"{prefix}_RAG_ADAPTER_MODULES", f"{prefix}_ADAPTER_MODULES"))
            ),
        )
        profile.ensure_dirs()
        return profile


_PROFILES: dict[str, RagProfile] = {}


def register_profile(profile: RagProfile) -> None:
    _PROFILES[profile.rag_id] = profile


def get_profile(rag_id: str) -> RagProfile:
    try:
        return _PROFILES[rag_id]
    except KeyError as exc:
        raise KeyError(
            f"未注册的 RAG 实例：{rag_id!r}；已注册：{', '.join(sorted(_PROFILES))}"
        ) from exc


def default_profile() -> RagProfile:
    return get_profile("genshin")


def registered_profile_ids() -> tuple[str, ...]:
    return tuple(sorted(_PROFILES))


def load_profiles_from_env() -> None:
    """加载 RAG_PROFILES 声明的实例；genshin 兼容 GENSHIN_*。"""
    _PROFILES.clear()
    for rag_id in _env_csv("RAG_PROFILES", "genshin"):
        legacy = "GENSHIN" if rag_id == "genshin" else None
        register_profile(RagProfile.from_env(rag_id, legacy_namespace=legacy))
    profile = default_profile()
    # jieba 等库默认写系统临时目录，这里重定向到工程内，避免写 C 盘。
    os.environ["TMP"] = str(profile.tmp_dir)
    os.environ["TEMP"] = str(profile.tmp_dir)
    tempfile.tempdir = str(profile.tmp_dir)


load_profiles_from_env()

__all__ = [
    "RagProfile",
    "default_profile",
    "get_profile",
    "load_profiles_from_env",
    "register_profile",
    "registered_profile_ids",
]
