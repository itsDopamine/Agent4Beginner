"""素材解析：PDF 走 MinerU OCR，表格图走 MinerU，人物关系图走多模态模型。

本模块只在离线入库脚本中调用；API 服务启动与问答都不会触发 OCR。
"""

from __future__ import annotations

import base64
import hashlib
import os
import re
from pathlib import Path

from genshin.common.config import CACHE_DIR
from genshin.common.logger import logger

PDF_SUFFIXES = {".pdf"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}

_WATERMARK_PATTERNS = [
    re.compile(r"Free Books\s*[·•]?\s*Not for Sale", re.IGNORECASE),
    re.compile(r"UID\s*[:：]\s*\d+", re.IGNORECASE),
    re.compile(r"https?://\S+", re.IGNORECASE),
]


def clean_text(text: str) -> str:
    """去掉水印与多余空行，保留正文结构。"""
    for pattern in _WATERMARK_PATTERNS:
        text = pattern.sub("", text)
    text = text.replace("\x0c", "\n")
    lines = [line.rstrip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line.strip())


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def page_hash(file_digest: str, page: int) -> str:
    """文件 hash 变了，其下所有页的 key 都会变，从而触发重处理。"""
    return hashlib.sha256(f"{file_digest}:{page}".encode("utf-8")).hexdigest()


def pdf_page_count(path: Path) -> int:
    from pypdf import PdfReader

    return len(PdfReader(str(path)).pages)


def _mineru_client():
    """MinerU 4.x 的云 API 入口；token 取自 backend/.env 的 MINERU_TOKEN。"""
    from mineru import MinerUApiParser

    token = os.getenv("MINERU_TOKEN")
    if not token:
        raise RuntimeError("未配置 MINERU_TOKEN，无法解析扫描 PDF")
    return MinerUApiParser(api_key=token, ocr_mode="ocr")


def load_pdf_pages(path: Path, start: int, end: int) -> str:
    """解析 PDF 的 [start, end] 闭区间页，返回清洗后的 Markdown。

    MinerU 4.x 直接支持 page_range，无需先把 919 页切成临时文件。
    """
    parser = _mineru_client()
    try:
        result = parser.parse(str(path), page_range=f"{start}-{end}")
        return clean_text(result.markdown() or "")
    finally:
        parser.close()


def _prepare_image_for_upload(path: Path) -> Path:
    """MinerU 云 API 有单文件大小限制；原图分辨率保留，只换成高质量 JPEG。"""
    if path.stat().st_size <= 8 * 1024 * 1024:
        return path
    from PIL import Image

    prepared = CACHE_DIR / f"_mineru_{path.stem[:20]}.jpg"
    with Image.open(path) as image:
        image.convert("RGB").save(prepared, quality=92)
    return prepared


def load_image_text(path: Path, doc_type: str) -> str:
    """表格图用 MinerU 保留行列；关系图用多模态模型理解拓扑。"""
    if doc_type == "table":
        prepared = _prepare_image_for_upload(path)
        parser = _mineru_client()
        try:
            result = parser.parse(str(prepared))
            return clean_text(result.markdown() or "")
        finally:
            parser.close()
            if prepared != path:
                prepared.unlink(missing_ok=True)
    return clean_text(_describe_graph(path))


def _describe_graph(path: Path) -> str:
    """用多模态模型把人物关系图转成「人物：关系描述」文本。"""
    from langchain.chat_models import init_chat_model
    from langchain.messages import HumanMessage
    from PIL import Image

    # 大图先等比缩小，避免 base64 数据体过大；关系图仅保留人物与连线文字
    preview = CACHE_DIR / f"_preview_{path.stem[:20]}.jpg"
    with Image.open(path) as image:
        image.thumbnail((2400, 2400))
        image.convert("RGB").save(preview, quality=90)

    encoded = base64.b64encode(preview.read_bytes()).decode("ascii")
    preview.unlink(missing_ok=True)
    data_url = f"data:image/jpeg;base64,{encoded}"

    prompt = (
        "这是一张原神至冬/愚人众人物关系图。请完整提取图中所有人物节点及其关系，"
        "按「人物：与某某的关系（杀死/生育/效忠/收养/合作等）」逐行输出。"
        "不要概括、不要遗漏人物，不要添加图中没有的信息。"
    )
    model = init_chat_model(
        model=os.getenv("GENSHIN_VISION_MODEL") or os.getenv("QWEN_OMNI_MODEL"),
        model_provider="openai",
        base_url=os.getenv("DASHSCOPE_BASE_URL"),
        api_key=os.getenv("DASHSCOPE_API_KEY"),
    )
    response = model.invoke([
        HumanMessage(content=[
            {"type": "image", "url": data_url},
            {"type": "text", "text": prompt},
        ])
    ])
    content = response.content
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        )
    return str(content)


def cache_path(key: str, suffix: str = ".md") -> Path:
    return CACHE_DIR / f"{key[:24]}{suffix}"


def save_cache(key: str, text: str) -> Path:
    path = cache_path(key)
    path.write_text(text, encoding="utf-8")
    return path


def load_cache(key: str) -> str | None:
    path = cache_path(key)
    if not path.exists():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        logger.warning("读取解析缓存失败 %s: %s", path, exc)
        return None
