"""DashScope 兼容接口的 embedding 封装。

建库和查询必须共用同一个模型；按 profile 的 embedding_model 缓存客户端，
不同知识库使用不同模型时互不覆盖。
"""

from __future__ import annotations

import os

from langchain_openai import OpenAIEmbeddings
from pydantic import SecretStr

from app.rag.config import RagProfile, default_profile

_embeddings: dict[str, OpenAIEmbeddings] = {}


def get_embeddings(profile: RagProfile | None = None) -> OpenAIEmbeddings:
    p = profile or default_profile()
    client = _embeddings.get(p.embedding_model)
    if client is None:
        api_key = os.getenv("DASHSCOPE_API_KEY")
        # 该兼容端点要求 input 直接传字符串列表；默认的 tiktoken 预分词会
        # 改成 token id 列表，服务端会报 Field required: input.contents。
        client = OpenAIEmbeddings(
            model=p.embedding_model,
            base_url=os.getenv("DASHSCOPE_BASE_URL"),
            api_key=SecretStr(api_key) if api_key else None,
            check_embedding_ctx_length=False,
            tiktoken_enabled=False,
        )
        _embeddings[p.embedding_model] = client
    return client
