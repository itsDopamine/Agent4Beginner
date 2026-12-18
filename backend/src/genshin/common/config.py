"""原神世界观 Agent 的路径与环境配置。

后端命令仍需在 backend/ 下执行；这里从文件位置反推 backend/ 作为项目根，
并复用同一份 backend/.env（密钥不写进代码）。
"""

import os
from pathlib import Path

from dotenv import load_dotenv

GENSHIN_DIR = Path(__file__).resolve().parents[1]      # backend/src/genshin
PROJECT_ROOT = GENSHIN_DIR.parent.parent               # backend/
ENV_PATH = PROJECT_ROOT / ".env"

load_dotenv(ENV_PATH)

ASSETS_DIR = GENSHIN_DIR / "assets"
DB_DIR = GENSHIN_DIR / "db"
CACHE_DIR = DB_DIR / "ingest_cache"
CHAT_DB_PATH = DB_DIR / "genshin_chat.db"
INGEST_STATE_PATH = DB_DIR / "ingest_state.json"

# Milvus Lite 默认落在工程内的 db 目录，数据随工程走、不写用户目录；配置 MILVUS_URI 后可切到 Standalone。
# 注意：Windows 上 FAISS 无法处理中文路径，工程路径需保持纯 ASCII（如 f:/tmp/Agent0）。
MILVUS_URI = os.getenv("MILVUS_URI") or str(DB_DIR / "milvus.db")
MILVUS_TOKEN = os.getenv("MILVUS_TOKEN") or ""
if "://" not in MILVUS_URI:
    Path(MILVUS_URI).parent.mkdir(parents=True, exist_ok=True)

# 建库与查询必须用同一个 embedding 模型；换模型要新建 collection
EMBEDDING_MODEL = os.getenv("GENSHIN_EMBEDDING_MODEL") or "text-embedding-v4"
EMBEDDING_DIM = int(os.getenv("GENSHIN_EMBEDDING_DIM", "1024"))
COLLECTION_NAME = os.getenv("GENSHIN_COLLECTION") or "genshin_lore"

DEFAULT_MODEL = (
    os.getenv("GENSHIN_DEFAULT_MODEL")
    or os.getenv("QWEN4_MAX_MODEL")
    or os.getenv("QWEN_OMNI_MODEL")
)

DB_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR.mkdir(parents=True, exist_ok=True)
