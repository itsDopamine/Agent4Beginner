"""单应用架构的统一路径与全局配置基准。

后端命令仍在 backend/ 下执行；这里从文件位置反推 backend/ 作为项目根，
并复用同一份 backend/.env。领域专属配置（如 genshin 的 RAG 参数）仍留在各自包。
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# 本文件在 backend/src/app/core/config.py：parents[0]=core, [1]=app, [2]=src, [3]=backend。
# 迁移到 app/ 包后层级深一层，路径基准由 parents[2] 改为 parents[3]。
BACKEND_ROOT = Path(__file__).resolve().parents[3]  # backend/
SRC_ROOT = BACKEND_ROOT / "src"                      # backend/src
APP_ROOT = SRC_ROOT / "app"                          # backend/src/app
REPO_ROOT = BACKEND_ROOT.parent                      # 仓库根
ENV_PATH = BACKEND_ROOT / ".env"

# 登录态 Cookie 名的单一事实源：身份中间件、账号服务、账号路由共用。
SESSION_COOKIE_NAME = "agent0_session"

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


# ---- 模型网关配置（供应商相关的清单集中在此，换网关只改本段） ----
# 聊天模型走 OpenAI 兼容接口；地址与密钥由环境变量注入，能力层不直接读具体厂商变量名。
MODEL_BASE_URL = os.getenv("DASHSCOPE_BASE_URL")
MODEL_API_KEY = os.getenv("DASHSCOPE_API_KEY")


def _env_csv(name: str, default: str) -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


def _env_nonneg_int(*names: str, default: int) -> int:
    """按多个键名依次查找，取第一个显式设置值；非法值回退默认，负值归零。

    统一预算解析入口：带 try/except，避免非法环境变量让每次模型调用崩溃。
    """
    for name in names:
        raw = (os.getenv(name) or "").strip()
        if not raw:
            continue
        try:
            return max(0, int(raw))
        except ValueError:
            return default
    return max(0, default)


# ---- Agent 运行预算（基础能力，所有模式统一启用） ----
# 调用上限防 agent 工具循环失控；上下文预算防多轮/多工具结果把输入 token 撑爆。
# 默认开启（不再是 0=不限），可用环境变量覆盖；设为 0 仅关闭该项，属显式决定。
MAX_TOOL_CALLS_PER_TURN = _env_nonneg_int("AGENT_MAX_TOOL_CALLS_PER_TURN", default=4)
MAX_MODEL_CALLS_PER_TURN = _env_nonneg_int("AGENT_MAX_MODEL_CALLS_PER_TURN", default=6)

# 上下文组装预算：近期轮数、历史回答/摘要长度、当前轮工具结果总量。
HISTORY_MAX_TURNS = _env_nonneg_int("AGENT_HISTORY_MAX_TURNS", default=4)
HISTORY_ANSWER_MAX_CHARS = _env_nonneg_int("AGENT_HISTORY_ANSWER_MAX_CHARS", default=1200)
HISTORY_DIGEST_MAX_CHARS = _env_nonneg_int("AGENT_HISTORY_DIGEST_MAX_CHARS", default=1000)
CURRENT_TURN_TOOL_BUDGET_CHARS = _env_nonneg_int(
    "AGENT_CURRENT_TURN_TOOL_BUDGET_CHARS", default=10000
)
# 工具结果裁剪上限：统一使用 AGENT_* 键。
WEB_SEARCH_MAX_CHARS = _env_nonneg_int("AGENT_WEB_SEARCH_MAX_CHARS", default=2000)
TOOL_RESULT_MAX_CHARS = _env_nonneg_int("AGENT_TOOL_RESULT_MAX_CHARS", default=5000)
# 给模型看的来源目录：每条附带的摘要片段长度。0=不带摘要（退化为旧行为）。
CATALOG_SNIPPET_CHARS = _env_nonneg_int("AGENT_CATALOG_SNIPPET_CHARS", default=160)
# 中间工具轮里模型思考字段的保留长度：思考主要用于展示，回传过多会放大 token。
REASONING_MAX_CHARS = _env_nonneg_int("AGENT_REASONING_MAX_CHARS", default=600)

# 模型选择器优先展示的模型与类型兜底；顺序即展示优先级。
PREFERRED_MODELS = _env_csv(
    "AGENT_PREFERRED_MODELS",
    "qwen4-max,qwen3.5-omni-plus,deepseek-v4.1-flash,qwen-mt-flash,decision-model",
)
MODEL_TYPES = {
    "qwen4-max": "Text",
    "qwen3.5-omni-plus": "Multimodal",
    "deepseek-v4.1-flash": "Text",
    "qwen-mt-flash": "Text",
    "decision-model": "Text",
}
EXPOSED_MODEL_TYPES = _env_csv("AGENT_MODEL_TYPES", "Text,Multimodal")
RESULT_LIMIT = max(1, int(os.getenv("AGENT_MODEL_RESULT_LIMIT", "5")))
# 排除不支持工具调用的模型（小写匹配）。
MODELS_EXCLUDE = {
    name.lower() for name in _env_csv("AGENT_MODELS_EXCLUDE", "qwen-mt-flash,decision-model")
}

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
    "BACKEND_ROOT", "SRC_ROOT", "APP_ROOT", "REPO_ROOT", "ENV_PATH", "DATA_DIR",
    "SESSION_COOKIE_NAME",
    "SESSION_DB_PATH", "DEFAULT_MODEL", "STATIC_CANDIDATES", "resolve_static_dir",
    "PREFERRED_MODELS", "MODEL_TYPES", "EXPOSED_MODEL_TYPES", "RESULT_LIMIT",
    "MODELS_EXCLUDE", "MODEL_BASE_URL", "MODEL_API_KEY",
    "MAX_TOOL_CALLS_PER_TURN", "MAX_MODEL_CALLS_PER_TURN",
    "HISTORY_MAX_TURNS", "HISTORY_ANSWER_MAX_CHARS", "HISTORY_DIGEST_MAX_CHARS",
    "CURRENT_TURN_TOOL_BUDGET_CHARS", "WEB_SEARCH_MAX_CHARS", "TOOL_RESULT_MAX_CHARS",
    "CATALOG_SNIPPET_CHARS", "REASONING_MAX_CHARS",
]
