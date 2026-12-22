"""适配器公共基类：指纹、解析缓存与有效性校验。"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path

from app.rag import loaders
from app.rag.config import RagProfile
from app.rag.contracts import DocumentPart, ParsedDocument, SourceSpec


class BaseAdapter:
    """默认按文件内容 SHA-256 做指纹，并复用 profile 的解析缓存目录。"""

    kind: str = ""
    suffixes: frozenset[str] = frozenset()
    default_doc_type: str = "text"
    adapter_version: int = 1
    # True 表示指纹不能只靠静态输入判断，必须解析后才知道内容是否变化（如网页 URL）。
    refresh_required: bool = False

    def fingerprint(self, spec: SourceSpec) -> str:
        if spec.path is None:
            return hashlib.sha256(spec.id.encode("utf-8")).hexdigest()
        return loaders.file_sha256(spec.path)

    def cache_key(
        self,
        spec: SourceSpec,
        part_key: str,
        doc_type: str,
        profile: RagProfile | None = None,
    ) -> str:
        digest = self.fingerprint(spec)
        # PDF/图片沿用原缓存键，保证既有解析缓存与本次改造无缝复用。
        if self.kind not in ("pdf", "image"):
            digest = hashlib.sha256(
                f"{digest}:{self.kind}:{self.adapter_version}".encode()
            ).hexdigest()
        return loaders.parse_cache_key(digest, part_key, doc_type, profile)

    def cached_text(
        self,
        spec: SourceSpec,
        part_key: str,
        doc_type: str,
        *,
        force: bool,
        parse_fn: Callable[[], str],
        profile: RagProfile | None = None,
    ) -> str:
        key = self.cache_key(spec, part_key, doc_type, profile)
        if not force:
            cached = loaders.load_cache(key, profile)
            if cached is not None and loaders.is_valid_parse(cached, doc_type):
                return cached
        text = loaders.clean_text(parse_fn())
        if not loaders.is_valid_parse(text, doc_type):
            raise ValueError(f"解析结果无效：{spec.id} / {part_key}（{doc_type}）")
        loaders.save_cache(key, text, profile)
        return text

    def parse(
        self,
        spec: SourceSpec,
        *,
        force: bool = False,
        profile: RagProfile | None = None,
    ) -> ParsedDocument:
        raise NotImplementedError

    def part(
        self,
        spec: SourceSpec,
        *,
        key: str,
        content: str,
        doc_type: str | None = None,
        metadata: dict | None = None,
    ) -> DocumentPart:
        return DocumentPart(
            key=key,
            content=content,
            metadata={"source": spec.id, "page": 0, **(metadata or {})},
        )

    def document(
        self,
        spec: SourceSpec,
        parts: list[DocumentPart],
        *,
        doc_type: str | None = None,
        fingerprint: str | None = None,
    ) -> ParsedDocument:
        return ParsedDocument(
            source_id=spec.id,
            kind=self.kind,
            doc_type=doc_type or spec.doc_type or self.default_doc_type,
            fingerprint=fingerprint or self.fingerprint(spec),
            parts=parts,
            metadata=dict(spec.metadata),
        )


def require_path(spec: SourceSpec) -> Path:
    if spec.path is None or not spec.path.is_file():
        raise FileNotFoundError(f"素材文件不存在：{spec.path or spec.id}")
    return spec.path
