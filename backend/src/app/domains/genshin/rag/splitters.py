"""按素材类型做结构感知切分。

PDF 解析结果是有标题层级的 Markdown；两张表格图按「表头 + 若干行」切，
人物关系图按人物节点聚合关系边，避免把表格/拓扑拆散。
"""

from __future__ import annotations

import re
from collections import OrderedDict

from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

from app.core.config import _env_positive_int

SPLITTER_VERSION = _env_positive_int("GENSHIN_RAG_SPLITTER_VERSION", default=2)

HEADERS = [
    ("#", "h1"),
    ("##", "h2"),
    ("###", "h3"),
]
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150
MAX_CONTENT_LENGTH = 3500
TABLE_GROUP_ROWS = 12
GRAPH_GROUP_CHARS = 1500

_IMAGE_PLACEHOLDER = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_TABLE_SEPARATOR = re.compile(r"^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?$")
_RELATION_SPLIT = re.compile(r"\s*(?:->|→|—|–|：|:)\s*")
_HEADING_LINE = re.compile(r"^(?:#{1,6}\s*|\*\*)(.+?)(?:\*\*)?$")
_GRAPH_SKIP_PREFIXES = ("以下", "说明", "备注", "提示", "（无", "(无")


def _chunks(text: str, metadata: dict, source: str, doc_type: str) -> list[dict]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=["\n\n", "\n", "。", "；", " ", ""],
    )
    result = []
    for index, piece in enumerate(splitter.split_text(text)):
        piece = piece.strip()
        if not piece:
            continue
        result.append({
            "id": f"{source}:{doc_type}:{index}",
            "content": piece[:MAX_CONTENT_LENGTH],
            "source": source,
            "doc_type": doc_type,
            "chunk_index": index,
            **metadata,
        })
    return result


def split_text(text: str, metadata: dict, doc_type: str = "text") -> list[dict]:
    """通用纯文本切分：txt/md/Office/网页等非结构图类来源共用。"""
    source = metadata.get("source", "unknown")
    return _chunks(text, metadata, source, doc_type)


def split_markdown(text: str, metadata: dict) -> list[dict]:
    """PDF：先按 Markdown 标题切，再对过长的段落递归切分。"""
    source = metadata.get("source", "unknown")
    header_splitter = MarkdownHeaderTextSplitter(headers_to_split_on=HEADERS)
    docs = header_splitter.split_text(text)
    chunks: list[dict] = []
    for doc in docs:
        heading = " / ".join(doc.metadata.values())
        body = f"{heading}\n{doc.page_content}" if heading else doc.page_content
        chunks.extend(_chunks(body, {**metadata, "section": heading}, source, "pdf"))
    if not chunks:
        chunks.extend(_chunks(text, metadata, source, "pdf"))
    # _chunks 在每个标题段内从 0 开始编号，这里统一重排；
    # id 带上分卷标识，避免多个分卷都从 0 开始而互相覆盖。
    part_key = metadata.get("page_range") or str(metadata.get("page", ""))
    for index, chunk in enumerate(chunks):
        chunk["id"] = f"{source}:pdf:{part_key}:{index}"
        chunk["chunk_index"] = index
    return chunks


def _strip_placeholders(lines: list[str]) -> list[str]:
    cleaned = []
    for line in lines:
        line = _IMAGE_PLACEHOLDER.sub("", line).strip()
        if line:
            cleaned.append(line)
    return cleaned


def split_table(text: str, metadata: dict, group_rows: int = TABLE_GROUP_ROWS) -> list[dict]:
    """表格图：识别表头与数据行，按行分组并重复表头，保留行列对应关系。"""
    source = metadata.get("source", "unknown")
    lines = _strip_placeholders([line.strip() for line in text.splitlines()])
    lines = [line for line in lines if line and not _TABLE_SEPARATOR.match(line)]
    if len(lines) < 2:
        return []

    header = lines[0]
    rows = lines[1:]
    chunks: list[dict] = []
    current: list[str] = []
    current_len = len(header)

    def flush() -> None:
        nonlocal current, current_len
        if not current:
            return
        index = len(chunks)
        body = f"表头：{header}\n" + "\n".join(current)
        chunks.append({
            "id": f"{source}:table:{index}",
            "content": body[:MAX_CONTENT_LENGTH],
            "source": source,
            "doc_type": "table",
            "chunk_index": index,
            **metadata,
        })
        current = []
        current_len = len(header)

    for row in rows:
        if current and (len(current) >= group_rows or current_len + len(row) + 1 > MAX_CONTENT_LENGTH - 20):
            flush()
        current.append(row)
        current_len += len(row) + 1
    flush()
    return chunks


def split_graph(text: str, metadata: dict) -> list[dict]:
    """人物关系图：按人物节点聚合其关系行，过长时按字符上限拆块。

    兼容两种转写格式：
    - 旧格式：每行「人物：与某某的关系（...）」；
    - 新格式：「**人物** / ### 人物」标题行 + 「- 关系 → 对象」条目行。
    """
    source = metadata.get("source", "unknown")
    groups: OrderedDict[str, list[str]] = OrderedDict()
    current_person = ""
    for raw in text.splitlines():
        line = _IMAGE_PLACEHOLDER.sub("", raw).strip()
        if not line:
            continue
        heading = _HEADING_LINE.match(line)
        if heading:
            name = heading.group(1).strip().strip("*").strip()
            if name:
                current_person = name[:40]
            continue
        line = re.sub(r"^[-*•\s\d.、]+", "", line).strip().rstrip("*").strip()
        if not line or not _RELATION_SPLIT.search(line):
            continue
        if line.startswith(_GRAPH_SKIP_PREFIXES):
            continue
        if current_person and "→" in line and "：" not in line and ":" not in line:
            relation = line
            line = f"{current_person}：{relation}"
            key = current_person
        else:
            pieces = _RELATION_SPLIT.split(line, maxsplit=1)
            key = pieces[0].strip()[:40]
        if not key:
            continue
        bucket = groups.setdefault(key, [])
        if line not in bucket:
            bucket.append(line)

    chunks: list[dict] = []
    for lines in groups.values():
        current: list[str] = []
        current_len = 0
        for line in lines:
            if current and current_len + len(line) + 1 > GRAPH_GROUP_CHARS:
                chunks.append(_graph_chunk(source, metadata, chunks, "\n".join(current)))
                current = []
                current_len = 0
            current.append(line)
            current_len += len(line) + 1
        if current:
            chunks.append(_graph_chunk(source, metadata, chunks, "\n".join(current)))
    return chunks


def _graph_chunk(source: str, metadata: dict, chunks: list[dict], content: str) -> dict:
    index = len(chunks)
    return {
        "id": f"{source}:graph:{index}",
        "content": content[:MAX_CONTENT_LENGTH],
        "source": source,
        "doc_type": "graph",
        "chunk_index": index,
        **metadata,
    }
