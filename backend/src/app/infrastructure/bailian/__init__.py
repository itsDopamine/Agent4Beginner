"""百炼（Model Studio）模型与额度查询 SDK。

与业务无关：不 import 项目内任何模块，不读取项目 .env。
调用方负责加载自己的配置，并通过参数传入凭证。

用法：
    from app.infrastructure.bailian import BailianClient

    client = BailianClient(api_key=..., base_url=...)
    models = client.list_models(fetch_all=True)
"""

from .client import BailianClient, ModelRecord, QuotaRecord
from .selection import select_models

__all__ = ["BailianClient", "ModelRecord", "QuotaRecord", "select_models"]
