from typing import Optional, List

from pydantic import BaseModel, Field

# --- 2. 数据模型 ---
class ChatRequest(BaseModel):
    message: str
    image_url: Optional[str] = None
    thread_id: str
    model: Optional[str] = None  # 不传则使用服务端默认模型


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