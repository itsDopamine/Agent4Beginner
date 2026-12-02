from typing import Optional, List

from pydantic import BaseModel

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