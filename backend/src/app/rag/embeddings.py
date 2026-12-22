"""DashScope 兼容接口的 embedding 封装。

建库和查询必须共用同一个模型；模型名来自配置，换模型需新建 collection。
"""

import os

from langchain_openai import OpenAIEmbeddings
from pydantic import SecretStr

from app.domains.genshin.config import EMBEDDING_MODEL

_embeddings: OpenAIEmbeddings | None = None


def get_embeddings() -> OpenAIEmbeddings:
    global _embeddings
    if _embeddings is None:
        # 该兼容端点要求 input 直接传字符串列表；默认的 tiktoken 预分词会
        # 改成 token id 列表，服务端会报 Field required: input.contents。
        api_key = os.getenv("DASHSCOPE_API_KEY")
        _embeddings = OpenAIEmbeddings(
            model=EMBEDDING_MODEL,
            base_url=os.getenv("DASHSCOPE_BASE_URL"),
            api_key=SecretStr(api_key) if api_key else None,
            check_embedding_ctx_length=False,
            tiktoken_enabled=False,
        )
    return _embeddings
