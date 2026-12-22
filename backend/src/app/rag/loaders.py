"""素材解析：PDF 按官方 200 页上限分卷走 MinerU，表格图走 MinerU，人物关系图走多模态模型。

本模块只在离线入库脚本中调用；API 服务启动与问答都不会触发 OCR。
"""

from __future__ import annotations

import base64
import hashlib
import os
import re
from pathlib import Path

from app.core.logging import logger
from app.domains.genshin.config import (
    CACHE_DIR,
    PDF_PART_BYTES,
    PDF_PART_PAGES,
    TMP_DIR,
    VISION_MODEL,
)

MINERU_TOKEN = os.getenv("MINERU_TOKEN") or ""
PARSE_TIER = os.getenv("MINERU_PARSE_TIER") or "standard"
PARSE_OCR_MODE = os.getenv("MINERU_PARSE_OCR_MODE") or "ocr"

PARSER_VERSION = 2

PDF_SUFFIXES = frozenset({".pdf"})
IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".webp"})

_IMAGE_PLACEHOLDER = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_TABLE_SEPARATOR = re.compile(r"^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?$")
_WATERMARK_PATTERNS = [
    re.compile(r"Free Books\s*[·•]?\s*Not for Sale", re.IGNORECASE),
    re.compile(r"UID\s*[:：]\s*\d+", re.IGNORECASE),
    re.compile(r"https?://\S+", re.IGNORECASE),
]


def clean_text(text: str) -> str:
    """去掉水印、图片占位符与多余空行，保留正文结构。"""
    for pattern in _WATERMARK_PATTERNS:
        text = pattern.sub("", text)
    text = _IMAGE_PLACEHOLDER.sub("", text)
    text = text.replace("\x0c", "\n")
    lines = [line.rstrip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line.strip())


def is_valid_parse(text: str, doc_type: str = "pdf") -> bool:
    """解析结果有效性校验：拒绝空文本与纯图片占位符。"""
    if not text:
        return False
    stripped = _IMAGE_PLACEHOLDER.sub("", text)
    dense = re.sub(r"\s+", "", stripped)
    if len(dense) < 20:
        return False
    if doc_type == "table":
        lines = [line.strip() for line in stripped.splitlines() if line.strip()]
        table_rows = [line for line in lines if line.startswith("|")]
        if len(table_rows) >= 2:
            return True
        data_rows = [line for line in lines if not _TABLE_SEPARATOR.match(line)]
        return len(data_rows) >= 3 and len(dense) >= 40
    return True


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def parse_cache_key(file_digest: str, part_key: str, doc_type: str) -> str:
    """解析缓存键：随文件、分卷、解析器版本、档位与模型变化而失效。"""
    vision = (VISION_MODEL or "") if doc_type == "graph" else ""
    raw = (
        f"{file_digest}:{part_key}:{doc_type}:{PARSER_VERSION}:"
        f"{PARSE_TIER}:{PARSE_OCR_MODE}:{vision}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def pdf_page_count(path: Path) -> int:
    from pypdf import PdfReader

    return len(PdfReader(str(path)).pages)


def pdf_part_ranges(total_pages: int, part_pages: int | None = None) -> list[tuple[int, int]]:
    """按官方单文件页数上限（≤200 页）划分闭区间分卷。"""
    size = min(200, max(1, part_pages or PDF_PART_PAGES))
    return [
        (start, min(start + size - 1, total_pages))
        for start in range(1, total_pages + 1, size)
    ]


def _mineru_client():
    """MinerU 精准解析 API 入口；token 取自 backend/.env 的 MINERU_TOKEN。"""
    from mineru import MinerUApiParser

    if not MINERU_TOKEN:
        raise RuntimeError("未配置 MINERU_TOKEN，无法解析扫描 PDF")
    return MinerUApiParser(api_key=MINERU_TOKEN, tier=PARSE_TIER, ocr_mode=PARSE_OCR_MODE)


def _parse_with_mineru(path: Path) -> str:
    if path.stat().st_size > PDF_PART_BYTES:
        raise ValueError(f"文件超过 MinerU 单文件体积上限: {path.name}")
    parser = _mineru_client()
    try:
        result = parser.parse(str(path))
        return clean_text(result.markdown() or "")
    finally:
        parser.close()


def extract_pdf_part(path: Path, start: int, end: int) -> Path:
    """用 pypdf 无损拆出 [start, end] 闭区间页到工程内临时目录。"""
    from pypdf import PdfReader, PdfWriter

    reader = PdfReader(str(path))
    writer = PdfWriter()
    for page_index in range(start - 1, end):
        writer.add_page(reader.pages[page_index])
    part_dir = TMP_DIR / "pdf_parts"
    part_dir.mkdir(parents=True, exist_ok=True)
    out_path = part_dir / f"part_{start}_{end}.pdf"
    with out_path.open("wb") as fh:
        writer.write(fh)
    return out_path


def load_pdf_part(path: Path, start: int, end: int) -> str:
    """解析单个 PDF 分卷（≤200 页 / ≤200MB），返回清洗后的 Markdown。"""
    if end - start + 1 > 200:
        raise ValueError(f"分卷页数超过官方 200 页上限: {start}-{end}")
    part_path = extract_pdf_part(path, start, end)
    try:
        return _parse_with_mineru(part_path)
    finally:
        part_path.unlink(missing_ok=True)


def _parse_image_tiles(path: Path, tiles: int = 3) -> str:
    """图片解析失败或结果无效时，沿长边切成带重叠的切片分别解析再合并。"""
    from PIL import Image

    tile_dir = TMP_DIR / "image_tiles"
    tile_dir.mkdir(parents=True, exist_ok=True)
    texts = []
    with Image.open(path) as image:
        width, height = image.size
        split_vertical = height >= width  # True: 沿高度切（上下拼），False: 沿宽度切（左右拼）
        long_side = height if split_vertical else width
        tile_size = max(1, long_side // tiles)
        overlap = max(0, tile_size // 12)
        for index in range(tiles):
            start = max(0, index * tile_size - overlap)
            end = long_side if index == tiles - 1 else min(long_side, (index + 1) * tile_size + overlap)
            box = (0, start, width, end) if split_vertical else (start, 0, end, height)
            tile_path = tile_dir / f"{path.stem[:12]}_{index}.png"
            image.crop(box).save(tile_path)
            try:
                text = _parse_with_mineru(tile_path)
            finally:
                tile_path.unlink(missing_ok=True)
            if text:
                texts.append(text)
    return clean_text("\n\n".join(texts))


def load_image_text(path: Path, doc_type: str) -> str:
    """表格图用 MinerU 保留行列（失败或无效时切片重试）；关系图用多模态模型理解拓扑。"""
    if doc_type == "table":
        text = ""
        try:
            text = _parse_with_mineru(path)
        except Exception as exc:
            logger.warning("表格图直接解析失败（%s），尝试切片重试: %s", exc, path.name)
        if is_valid_parse(text, "table"):
            return text
        logger.warning("表格图解析结果无效，尝试沿长边切片重试: %s", path.name)
        tiled = _parse_image_tiles(path)
        if not is_valid_parse(tiled, "table"):
            raise ValueError(f"表格图解析结果仍无效: {path.name}")
        return tiled
    text = clean_text(_describe_graph(path))
    if not is_valid_parse(text, "graph"):
        raise ValueError(f"关系图转写结果无效: {path.name}")
    return text


def _describe_graph(path: Path) -> str:
    """用多模态模型把人物关系图转成「人物：关系描述」文本。"""
    from langchain.chat_models import init_chat_model
    from langchain.messages import HumanMessage
    from PIL import Image

    if not VISION_MODEL:
        raise RuntimeError("未配置视觉模型（GENSHIN_VISION_MODEL 或 QWEN_OMNI_MODEL）")

    preview = TMP_DIR / f"_preview_{path.stem[:12]}.jpg"
    with Image.open(path) as image:
        image.thumbnail((2400, 2400))
        image.convert("RGB").save(preview, quality=90)

    try:
        encoded = base64.b64encode(preview.read_bytes()).decode("ascii")
    finally:
        preview.unlink(missing_ok=True)
    data_url = f"data:image/jpeg;base64,{encoded}"

    prompt = (
        "这是一张原神至冬/愚人众人物关系图。请完整提取图中所有人物节点及其关系，"
        "按「人物：与某某的关系（杀死/生育/效忠/收养/合作等）」逐行输出。"
        "每行形如：人物：关系 → 对象；不要总结、不要遗漏人物，不要添加图中没有的信息。"
    )
    model = init_chat_model(
        model=VISION_MODEL,
        model_provider="openai",
        base_url=os.getenv("DASHSCOPE_BASE_URL"),
        api_key=os.getenv("DASHSCOPE_API_KEY"),
        max_tokens=8192,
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
