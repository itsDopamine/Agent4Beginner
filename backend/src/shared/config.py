"""单应用架构的统一路径与全局配置基准。

后端命令仍在 backend/ 下执行；这里从文件位置反推 backend/ 作为项目根，
并复用同一份 backend/.env。领域专属配置（如 genshin 的 RAG 参数）仍留在各自包。
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_ROOT = Path(__file__).resolve().parents[2]  # backend/
SRC_ROOT = BACKEND_ROOT / "src"                      # backend/src
REPO_ROOT = BACKEND_ROOT.parent                      # 仓库根 Agent0
ENV_PATH = BACKEND_ROOT / ".env"

load_dotenv(ENV_PATH)

DATA_DIR = SRC_ROOT / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _session_db_path() -> Path:
    raw = (os.getenv("SESSION_DB_PATH") or "").strip()
    if raw:
        path = Path(raw).expanduser()
        return path if path.is_absolute() else (BACKEND_ROOT / path)
    return DATA_DIR / "sessions.db"


SESSION_DB_PATH = _session_db_path()

# 默认模型：通用优先用 QWEN_OMNI_MODEL，可全局覆盖。
DEFAULT_MODEL = (
    os.getenv("AGENT_DEFAULT_MODEL")
    or os.getenv("QWEN_OMNI_MODEL")
    or os.getenv("QWEN4_MAX_MODEL")
)

# 静态资源目录候选：环境变量 > 仓库根 frontend/out > 旧内置 static（兜底）。
STATIC_CANDIDATES = [
    os.getenv("STATIC_DIR"),
    str(REPO_ROOT / "frontend" / "out"),
    str(SRC_ROOT / "app" / "static"),
]


def resolve_static_dir() -> str:
    for candidate in STATIC_CANDIDATES:
        if candidate and os.path.exists(candidate):
            return candidate
    return STATIC_CANDIDATES[1]


__all__ = [
    "BACKEND_ROOT", "SRC_ROOT", "REPO_ROOT", "ENV_PATH", "DATA_DIR",
    "SESSION_DB_PATH", "DEFAULT_MODEL", "STATIC_CANDIDATES", "resolve_static_dir",
]
