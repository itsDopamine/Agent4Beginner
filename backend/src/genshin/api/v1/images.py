"""图片上传接口（原神服务独立实现）。

浏览器不直传 OSS，由后端中转并收口体积、类型与频率校验；
与私厨服务的实现有意重复，换取两个服务互不依赖。
"""

import asyncio
import os
import uuid
from collections import deque
from datetime import datetime
from time import monotonic

import alibabacloud_oss_v2 as oss
from fastapi import APIRouter, HTTPException, Request

from genshin.common import config  # noqa: F401  导入即加载 backend/.env
from genshin.common.logger import logger

router = APIRouter()

credentials_provider = oss.credentials.EnvironmentVariableCredentialsProvider()
cfg = oss.config.load_default()
cfg.credentials_provider = credentials_provider

OSS_REGION = os.getenv("OSS_REGION", "cn-beijing")
cfg.region = OSS_REGION
client = oss.Client(cfg)

OSS_ENDPOINT = os.getenv("OSS_ENDPOINT") or f"oss-{OSS_REGION}.aliyuncs.com"
OSS_BUCKET = os.getenv("OSS_BUCKET")

MAX_IMAGE_BYTES = 5 * 1024 * 1024
UPLOAD_LIMIT_PER_MINUTE = 20
RATE_WINDOW_SECONDS = 60

_IMAGE_SIGNATURES = (
    (b"\xff\xd8\xff", "jpg", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "png", "image/png"),
    (b"GIF87a", "gif", "image/gif"),
    (b"GIF89a", "gif", "image/gif"),
)

_rate_buckets: dict[str, deque[float]] = {}


def _detect_image(data: bytes) -> tuple[str, str] | None:
    for signature, ext, content_type in _IMAGE_SIGNATURES:
        if data.startswith(signature):
            return ext, content_type
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp", "image/webp"
    return None


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _prune_buckets(now: float) -> None:
    if len(_rate_buckets) <= 1000:
        return
    for ip in [
        ip for ip, bucket in _rate_buckets.items()
        if not bucket or now - bucket[-1] > RATE_WINDOW_SECONDS
    ]:
        _rate_buckets.pop(ip, None)


def _is_rate_limited(ip: str) -> bool:
    now = monotonic()
    _prune_buckets(now)
    bucket = _rate_buckets.setdefault(ip, deque())
    while bucket and now - bucket[0] > RATE_WINDOW_SECONDS:
        bucket.popleft()
    if len(bucket) >= UPLOAD_LIMIT_PER_MINUTE:
        return True
    bucket.append(now)
    return False


@router.post("/images")
async def upload_image(request: Request):
    if not OSS_BUCKET:
        raise HTTPException(status_code=500, detail="服务端未配置 OSS_BUCKET")

    if _is_rate_limited(_client_ip(request)):
        raise HTTPException(status_code=429, detail="上传过于频繁，请稍后再试")

    declared_length = request.headers.get("content-length")
    if declared_length and declared_length.isdigit() and int(declared_length) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="图片不能超过 5MB")

    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > MAX_IMAGE_BYTES:
            raise HTTPException(status_code=413, detail="图片不能超过 5MB")

    if not data:
        raise HTTPException(status_code=400, detail="缺少图片内容")

    detected = _detect_image(bytes(data))
    if not detected:
        raise HTTPException(status_code=415, detail="仅支持 jpg、png、gif、webp 图片")

    ext, content_type = detected
    key = f"uploads/{datetime.now():%Y/%m}/{uuid.uuid4().hex}.{ext}"

    try:
        await asyncio.to_thread(
            client.put_object,
            oss.PutObjectRequest(
                bucket=OSS_BUCKET,
                key=key,
                body=bytes(data),
                content_type=content_type,
                acl="public-read",
            ),
        )
    except Exception as exc:
        logger.error("上传图片到 OSS 失败: %s", exc)
        raise HTTPException(status_code=502, detail="图片上传失败，请稍后重试") from exc

    return {
        "url": f"https://{OSS_BUCKET}.{OSS_ENDPOINT}/{key}",
        "key": key,
        "contentType": content_type,
        "size": len(data),
    }
