"""按素材类型做结构感知切分。

PDF 解析结果是有标题层级的 Markdown；两张表格图按「表头 + 若干行」切，
人物关系图按人物节点聚合关系边，避免把表格/拓扑拆散。
"""

from __future__ import annotations

import re

from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

HEADERS = [
    ("#", "h1"),
    ("##", "h2"),
    ("###", "h3"),
]
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150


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
            "content": piece,
            "source": source,
            "doc_type": doc_type,
            "chunk_index": index,
            **metadata,
        })
    return result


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
    # _chunks 在每个标题段内从 0 开始编号，这里统一重排，避免跨段 id 冲突被 upsert 覆盖
    for index, chunk in enumerate(chunks):
        chunk["id"] = f"{source}:pdf:{index}"
        chunk["chunk_index"] = index
    return chunks


def split_table(text: str, metadata: dict, group_rows: int = 12) -> list[dict]:
    """表格图：每 group_rows 行成一块，首块带上表头，保留行列对应关系。"""
    source = metadata.get("source", "unknown")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return []
    header = lines[0]
    chunks = []
    for start in range(1, len(lines), group_rows):
        group = lines[start:start + group_rows]
        body = f"表头：{header}\n" + "\n".join(group)
        chunks.append({
            "id": f"{source}:table:{start}",
            "content": body,
            "source": source,
            "doc_type": "table",
            "chunk_index": start,
            **metadata,
        })
    return chunks


def split_graph(text: str, metadata: dict) -> list[dict]:
    """人物关系图：按人物节点聚合其所有关系描述。"""
    source = metadata.get("source", "unknown")
    groups: dict[str, list[str]] = {}
    for line in text.splitlines():
        line = re.sub(r"^[-*#\s]+", "", line).strip()
        if not line:
            continue
        pieces = re.split(r"\s*(?:->|—|–|-|：|:)\s*", line, maxsplit=1)
        key = pieces[0][:40]
        groups.setdefault(key, []).append(line)
    return [
        {
            "id": f"{source}:graph:{index}",
            "content": "\n".join(lines),
            "source": source,
            "doc_type": "graph",
            "chunk_index": index,
            **metadata,
        }
        for index, (_, lines) in enumerate(groups.items())
    ]
