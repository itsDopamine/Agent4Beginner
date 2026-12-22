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

    多个候选键时，某个键显式设置但非法会**继续尝试下一个键**，只有全部候选键
    都非法时才回退 default——否则后置的合法键会被前置的非法键挡住。
    """
    for name in names:
        raw = (os.getenv(name) or "").strip()
        if not raw:
            continue
        try:
            return max(0, int(raw))
        except ValueError:
            continue
    return max(0, default)


def _env_positive_int(*names: str, default: int) -> int:
    """解析正整数配置；非法值回退 default，最小为 1。"""
    value = _env_nonneg_int(*names, default=default)
    return max(1, value)


def _env_positive_float(*names: str, default: float) -> float:
    """解析正浮点配置；非法值回退 default，最小为一个小正数。"""
    for name in names:
        raw = (os.getenv(name) or "").strip()
        if not raw:
            continue
        try:
            value = float(raw)
        except ValueError:
            continue
        if value > 0:
            return value
    return default


def _env_nonneg_float(*names: str, default: float) -> float:
    """解析非负浮点配置；非法值回退 default。"""
    for name in names:
        raw = (os.getenv(name) or "").strip()
        if not raw:
            continue
        try:
            value = float(raw)
        except ValueError:
            continue
        if value >= 0:
            return value
    return max(0.0, default)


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
RESULT_LIMIT = _env_positive_int("AGENT_MODEL_RESULT_LIMIT", default=5)
# 排除不支持工具调用的模型（小写匹配）。
MODELS_EXCLUDE = {
    name.lower() for name in _env_csv("AGENT_MODELS_EXCLUDE", "qwen-mt-flash,decision-model")
}

# ---- 聊天请求参数上限（防 token 放大与滥用） ----
# 单条用户消息的最大字符数：超出直接拒绝，避免一次请求把输入 token 撑爆。
MAX_MESSAGE_CHARS = _env_positive_int("AGENT_MAX_MESSAGE_CHARS", default=8000)
# thread_id 最大长度：UUID 约 36 字符，留出余量即可。
MAX_THREAD_ID_CHARS = _env_positive_int("AGENT_MAX_THREAD_ID_CHARS", default=64)
# 允许客户端指定的模型白名单：只有列在这里的模型名才允许被请求，
# 避免任意模型名绕过模型选择器（既防未授权模型调用，也防 agent 缓存被撑爆）。
# 留空表示不启用严格白名单，只做字符集校验 + 排除不支持工具调用的模型。
REQUESTABLE_MODELS = {
    name.strip() for name in _env_csv("AGENT_REQUESTABLE_MODELS", "") if name.strip()
}
# agent 缓存（每个模式实例按模型名缓存）最多保留多少个模型，超出按 LRU 淘汰。
AGENT_CACHE_MAX_MODELS = _env_positive_int("AGENT_CACHE_MAX_MODELS", default=8)
# 模型名允许的字符集：字母数字、点、横线、下划线，长度上限 64。
MODEL_NAME_MAX_CHARS = 64

# ---- 限流（进程内令牌桶，多进程部署需换成网关限流） ----
# 登录：同一账号在窗口内允许的**失败**次数（成功不消耗额度）。
AUTH_LOGIN_RATE_LIMIT = _env_positive_int("AUTH_LOGIN_RATE_LIMIT", default=10)
# 登录：同一 IP 在窗口内允许的登录尝试总次数（成功失败都算），防暴力破解。
AUTH_LOGIN_IP_RATE_LIMIT = _env_positive_int("AUTH_LOGIN_IP_RATE_LIMIT", default=30)
AUTH_LOGIN_RATE_WINDOW_SECONDS = _env_positive_float(
    "AUTH_LOGIN_RATE_WINDOW_SECONDS", default=300.0
)
# 注册：同一 IP 在窗口内允许的注册次数（防批量注册）。
AUTH_REGISTER_RATE_LIMIT = _env_positive_int("AUTH_REGISTER_RATE_LIMIT", default=5)
AUTH_REGISTER_RATE_WINDOW_SECONDS = _env_positive_float(
    "AUTH_REGISTER_RATE_WINDOW_SECONDS", default=3600.0
)
# 对话流：同一用户窗口内允许的请求数（防刷额度）。
CHAT_RATE_LIMIT = _env_positive_int("CHAT_RATE_LIMIT", default=60)
CHAT_RATE_WINDOW_SECONDS = _env_positive_float(
    "CHAT_RATE_WINDOW_SECONDS", default=60.0
)
# 图片上传：同一 IP 窗口内允许的上传次数。
IMAGE_UPLOAD_RATE_LIMIT = _env_positive_int("IMAGE_UPLOAD_RATE_LIMIT", default=20)
IMAGE_UPLOAD_RATE_WINDOW_SECONDS = _env_positive_float(
    "IMAGE_UPLOAD_RATE_WINDOW_SECONDS", default=60.0
)
# 图片上传：同一用户窗口内允许的上传次数（IP 可被轮换，用户维度是第二道闸）。
IMAGE_UPLOAD_USER_RATE_LIMIT = _env_positive_int(
    "IMAGE_UPLOAD_USER_RATE_LIMIT", default=30
)

# 静态资源目录候选：环境变量 > 仓库根 frontend/out > 旧内置 static（兜底）。
STATIC_CANDIDATES: list[str] = [
    os.getenv("STATIC_DIR") or "",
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
    "MAX_MESSAGE_CHARS", "MAX_THREAD_ID_CHARS", "REQUESTABLE_MODELS",
    "AGENT_CACHE_MAX_MODELS", "MODEL_NAME_MAX_CHARS",
    "AUTH_LOGIN_RATE_LIMIT", "AUTH_LOGIN_RATE_WINDOW_SECONDS",
    "AUTH_LOGIN_IP_RATE_LIMIT", "AUTH_REGISTER_RATE_LIMIT",
    "AUTH_REGISTER_RATE_WINDOW_SECONDS",
    "CHAT_RATE_LIMIT", "CHAT_RATE_WINDOW_SECONDS",
    "IMAGE_UPLOAD_RATE_LIMIT", "IMAGE_UPLOAD_RATE_WINDOW_SECONDS",
    "IMAGE_UPLOAD_USER_RATE_LIMIT",
]
