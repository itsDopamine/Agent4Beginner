"""共享的异常判定：把各 SDK 形态不一、超时/限流这类语义挑出来。

放在 core 底座而不是某个模式里：任何模式、任何工具遇到超时都该用同一套判定，
避免"捕获了 builtin TimeoutError 却永远抓不到 httpx.ReadTimeout"这类静默失效。
"""

from __future__ import annotations

import httpx
import openai

# httpx.ReadTimeout / httpx.ConnectTimeout 与 openai.APITimeoutError 都**不是**
# 内置 TimeoutError 的子类（前者继承 httpx.HTTPError，后者继承 openai.APIError），
# 只写 `except TimeoutError` 是抓不到任何真实超时的。
TIMEOUT_EXCEPTIONS: tuple[type[BaseException], ...] = (
    TimeoutError,
    httpx.TimeoutException,
    openai.APITimeoutError,
)

# 网关侧的限流/鉴权错误：值得给用户一个"稍后再试"的明确提示，而不是通用报错。
RATE_LIMIT_EXCEPTIONS: tuple[type[BaseException], ...] = (
    httpx.HTTPStatusError,
    openai.RateLimitError,
)


def is_timeout(exc: BaseException) -> bool:
    """是否属于超时（含各类 SDK 的超时异常）。"""
    return isinstance(exc, TIMEOUT_EXCEPTIONS)


def is_rate_limited(exc: BaseException) -> bool:
    """是否是上游限流。"""
    return isinstance(exc, RATE_LIMIT_EXCEPTIONS)


__all__ = [
    "RATE_LIMIT_EXCEPTIONS",
    "TIMEOUT_EXCEPTIONS",
    "is_rate_limited",
    "is_timeout",
]
