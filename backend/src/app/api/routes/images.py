"""图片上传路由：POST /images。

浏览器不再直传 OSS，而是把图片交给后端中转：这样体积、类型和频率都能在服务端收口，
也避免把可写的预签名地址发给匿名客户端。
"""

import asyncio
import os
import uuid
from collections import deque
from datetime import datetime
from time import monotonic

import alibabacloud_oss_v2 as oss
from fastapi import APIRouter, HTTPException, Request

from app.core import config  # noqa: F401  # 导入即加载 backend/.env
from app.core.logging import logger

router = APIRouter()

# 从环境变量中加载凭证信息，用于身份验证
credentials_provider = oss.credentials.EnvironmentVariableCredentialsProvider()

# 加载SDK的默认配置，并设置凭证提供者
cfg = oss.config.load_default()
cfg.credentials_provider = credentials_provider

# 方式一：只填写Region（推荐）
# 必须指定Region ID，SDK会根据Region自动构造HTTPS访问域名
OSS_REGION = os.getenv("OSS_REGION", "cn-beijing")
cfg.region = OSS_REGION

# 使用配置好的信息创建OSS客户端
client = oss.Client(cfg)

# OSS 域名配置，未显式指定时按 Region 推导
OSS_ENDPOINT = os.getenv("OSS_ENDPOINT") or f"oss-{OSS_REGION}.aliyuncs.com"
OSS_BUCKET = os.getenv("OSS_BUCKET")

# 单张图片上限，与前端提示保持一致
MAX_IMAGE_BYTES = 5 * 1024 * 1024

# 每个 IP 每分钟最多申请的上传次数，防止接口被批量刷
UPLOAD_LIMIT_PER_MINUTE = 20
RATE_WINDOW_SECONDS = 60

# 按文件头识别真实图片类型，客户端传来的 Content-Type 和扩展名都不可信
_IMAGE_SIGNATURES = (
    (b"\xff\xd8\xff", "jpg", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "png", "image/png"),
    (b"GIF87a", "gif", "image/gif"),
    (b"GIF89a", "gif", "image/gif"),
)

_rate_buckets: dict[str, deque[float]] = {}


def _detect_image(data: bytes) -> tuple[str, str] | None:
    """返回 (扩展名, MIME 类型)，无法识别时返回 None。"""
    for signature, ext, content_type in _IMAGE_SIGNATURES:
        if data.startswith(signature):
            return ext, content_type
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp", "image/webp"
    return None


def _client_ip(request: Request) -> str:
    """取客户端 IP。uvicorn 默认只信任 127.0.0.1 转发来的 X-Forwarded-For，
    反向代理部署时用 --forwarded-allow-ips 指定代理地址即可，这里不再自行解析请求头。
    """
    return request.client.host if request.client else "unknown"


def _prune_buckets(now: float) -> None:
    """定期清理过期的 IP 记录，避免字典无限增长。"""
    if len(_rate_buckets) <= 1000:
        return
    for ip in [ip for ip, bucket in _rate_buckets.items() if not bucket or now - bucket[-1] > RATE_WINDOW_SECONDS]:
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
    """接收图片字节，校验后转存 OSS，返回可公网访问的地址。"""
    if not OSS_BUCKET:
        raise HTTPException(status_code=500, detail="服务端未配置 OSS_BUCKET")

    if _is_rate_limited(_client_ip(request)):
        raise HTTPException(status_code=429, detail="上传过于频繁，请稍后再试")

    declared_length = request.headers.get("content-length")
    if declared_length and declared_length.isdigit() and int(declared_length) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="图片不能超过 5MB")

    # 分块读取，避免在声明长度缺失时一次性读入超大文件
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
                # 模型和浏览器都要能匿名读取，桶为私有读时靠对象级 ACL 放行
                acl="public-read",
            ),
        )
    except Exception as exc:  # 网络或 OSS 侧错误统一转成可读提示
        logger.error("上传图片到 OSS 失败: %s", exc)
        raise HTTPException(status_code=502, detail="图片上传失败，请稍后重试")

    return {
        "url": f"https://{OSS_BUCKET}.{OSS_ENDPOINT}/{key}",
        "key": key,
        "contentType": content_type,
        "size": len(data),
    }
