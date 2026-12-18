"""Pydantic 请求/响应模型，字段与原私厨服务保持一致以便前端复用。"""

from typing import Optional

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str
    image_url: Optional[str] = None
    thread_id: str
    model: Optional[str] = None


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
