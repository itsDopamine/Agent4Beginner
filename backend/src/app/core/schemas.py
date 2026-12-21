"""共享请求/响应模型：全应用唯一的 Pydantic schema 定义处。

统一 ChatRequest：agent 缺省 general；image_url 仅图片模式使用；regenerate 仅
需要重新生成的模式使用。
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    """统一对话请求。"""

    message: str = ""
    thread_id: str
    agent: str = "general"
    model: Optional[str] = None
    image_url: Optional[str] = None
    regenerate: bool = False
    # 深度思考开关：None=不干预（沿用模型默认），True/False=显式开/关
    enable_thinking: Optional[bool] = None


class ModelOption(BaseModel):
    """前端可选模型项。"""

    model: str
    type: str
    remaining: float
    total: float
    remaining_percent: Optional[float] = None
    usage_percent: Optional[float] = None
    expires_at: Optional[int] = None


class SessionRenameRequest(BaseModel):
    """重命名历史会话。"""

    title: str = Field(min_length=1, max_length=60)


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
    "ChatRequest", "ModelOption", "SessionRenameRequest",
    "AuthCredentials", "UsernameUpdate", "PasswordUpdate",
]
