"""RAG 素材接入与更新策略契约。

素材来源（本地文件、网页 URL 或未来新增形态）统一由 SourceAdapter 适配为
ParsedDocument，入库主流程只依赖本模块的抽象，不感知具体格式。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from app.rag.config import RagProfile


@dataclass(frozen=True)
class SourceSpec:
    """一条素材声明：来自 manifest 或素材目录自动发现。"""

    id: str
    kind: str
    path: Path | None = None
    url: str | None = None
    doc_type: str = "text"
    enabled: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class DocumentPart:
    """适配后的单个可切分片段（如 PDF 的一个分卷、一张图、一个网页）。"""

    key: str
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ParsedDocument:
    """统一中间表示：入库策略只消费这一种结构。"""

    source_id: str
    kind: str
    doc_type: str
    fingerprint: str
    parts: list[DocumentPart]
    metadata: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class SourceAdapter(Protocol):
    """新增素材格式只需实现该协议并注册，不改入库主流程。"""

    kind: str
    suffixes: frozenset[str]
    default_doc_type: str

    def fingerprint(self, spec: SourceSpec) -> str: ...

    def parse(
        self,
        spec: SourceSpec,
        *,
        force: bool = False,
        profile: RagProfile | None = None,
    ) -> ParsedDocument: ...


@dataclass
class UpdateResult:
    """一次全量或增量更新的结果摘要。"""

    mode: str
    total: int = 0
    added: int = 0
    updated: int = 0
    unchanged: int = 0
    removed: int = 0
    chunks: int = 0
    written: int = 0
    deleted: int = 0
    failures: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    dry_run: bool = False
    collection: str = ""
    rag_id: str = ""


@runtime_checkable
class UpdateStrategy(Protocol):
    """全量与增量是两条相互独立的更新路径，可按需切换。"""

    mode: str

    def run(
        self,
        specs: list[SourceSpec],
        *,
        dry_run: bool = False,
        force: bool = False,
        target_collection: str | None = None,
        part_keys: set[str] | None = None,
        only_ids: set[str] | None = None,
        activate: bool = True,
    ) -> UpdateResult: ...


__all__ = [
    "DocumentPart",
    "ParsedDocument",
    "SourceAdapter",
    "SourceSpec",
    "UpdateResult",
    "UpdateStrategy",
]
