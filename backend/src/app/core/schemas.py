"""共享请求/响应模型：全应用唯一的 Pydantic schema 定义处。

统一 ChatRequest：agent 缺省 general；image_url 仅图片模式使用；regenerate 仅
需要重新生成的模式使用。

请求边界在这里收口：thread_id / model / agent 都是客户端可控的字符串，
不校验就会一路打进 checkpoint 复合键与业务表主键，因此统一加上长度与
字符集限制（见 app.core.config 的上限常量）。
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.core.config import (
    MAX_MESSAGE_CHARS,
    MAX_THREAD_ID_CHARS,
    MODEL_NAME_MAX_CHARS,
)

# 会话键：前端用 UUID v4，兼容字母数字、点、横线、下划线。
THREAD_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]*$"
# 模型名：与后端白名单校验同一套字符集。
MODEL_NAME_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]*$"
# 模式 key：小写字母开头，可含数字与横线。
AGENT_KEY_PATTERN = r"^[a-z][a-z0-9-]*$"
# Milvus collection 名：字母开头，只含字母数字下划线。
COLLECTION_NAME_PATTERN = r"^[A-Za-z][A-Za-z0-9_]{0,63}$"

# 路由层复用：query / path 参数不是请求体，不会走 ChatRequest 的校验，
# 这里提供同一套约束的 Annotated 类型，避免各路由自己写一套。
ThreadIdParam = Annotated[
    str,
    Field(min_length=1, max_length=MAX_THREAD_ID_CHARS, pattern=THREAD_ID_PATTERN),
]


class ChatRequest(BaseModel):
    """统一对话请求。"""

    # 单条消息长度上限：超出直接 422，避免一次请求把输入 token 撑爆。
    message: str = Field(default="", max_length=MAX_MESSAGE_CHARS)
    # thread_id 是 checkpoint 复合键与业务表主键的一部分，必须非空且长度受限。
    thread_id: str = Field(
        min_length=1,
        max_length=MAX_THREAD_ID_CHARS,
        pattern=THREAD_ID_PATTERN,
    )
    agent: str = Field(default="general", max_length=32, pattern=AGENT_KEY_PATTERN)
    model: str | None = Field(
        default=None, max_length=MODEL_NAME_MAX_CHARS, pattern=MODEL_NAME_PATTERN
    )
    image_url: str | None = Field(default=None, max_length=2048)
    regenerate: bool = False
    # 深度思考开关：None=不干预（沿用模型默认），True/False=显式开/关
    enable_thinking: bool | None = None


class ModelOption(BaseModel):
    """前端可选模型项。"""

    model: str
    type: str
    remaining: float
    total: float
    remaining_percent: float | None = None
    usage_percent: float | None = None
    expires_at: int | None = None


class SessionRenameRequest(BaseModel):
    """重命名历史会话。"""

    title: str = Field(min_length=1, max_length=60)


class RagUpdateRequest(BaseModel):
    """知识库维护请求：全量与增量由 mode 显式切换。"""

    mode: Literal["incremental", "full"] = "incremental"
    dry_run: bool = False
    force: bool = False
    only_ids: list[Annotated[str, Field(min_length=1, max_length=256)]] | None = None
    collection: str | None = Field(
        default=None, max_length=64, pattern=COLLECTION_NAME_PATTERN
    )


# ---- 账号域请求模型（原先内联在 auth.py，集中于此） ----
class AuthCredentials(BaseModel):
    username: str = ""
    password: str = ""


class UsernameUpdate(BaseModel):
    username: str = ""


class PasswordUpdate(BaseModel):
    current_password: str = ""
    new_password: str = ""
    username: str = ""
    password: str = ""


__all__ = [
    "ChatRequest", "ModelOption", "SessionRenameRequest", "RagUpdateRequest",
    "AuthCredentials", "UsernameUpdate", "PasswordUpdate",
    "ThreadIdParam", "THREAD_ID_PATTERN", "MODEL_NAME_PATTERN", "AGENT_KEY_PATTERN",
    "COLLECTION_NAME_PATTERN",
]
