"""纯文本适配器：txt / md / markdown，零外部解析依赖。"""

from __future__ import annotations

from app.rag.config import RagProfile
from app.rag.contracts import ParsedDocument, SourceSpec
from app.rag.sources.base import BaseAdapter, require_path


class TextAdapter(BaseAdapter):
    kind = "text"
    suffixes = frozenset({".txt", ".md", ".markdown"})
    default_doc_type = "text"

    def parse(
        self,
        spec: SourceSpec,
        *,
        force: bool = False,
        profile: RagProfile | None = None,
    ) -> ParsedDocument:
        path = require_path(spec)
        text = self.cached_text(
            spec,
            "full",
            self.default_doc_type,
            force=force,
            parse_fn=lambda: path.read_text(encoding="utf-8", errors="replace"),
            profile=profile,
        )
        return self.document(
            spec,
            [self.part(spec, key="full", content=text)],
            doc_type=self.default_doc_type,
        )
