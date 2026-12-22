"""PDF 适配器：按 MinerU 官方 200 页 / 体积上限分卷解析。"""

from __future__ import annotations

from functools import partial

from app.rag import loaders
from app.rag.config import RagProfile
from app.rag.contracts import ParsedDocument, SourceSpec
from app.rag.sources.base import BaseAdapter, require_path


class PdfAdapter(BaseAdapter):
    kind = "pdf"
    suffixes = loaders.PDF_SUFFIXES
    default_doc_type = "pdf"

    def parse(
        self,
        spec: SourceSpec,
        *,
        force: bool = False,
        profile: RagProfile | None = None,
    ) -> ParsedDocument:
        path = require_path(spec)
        total_pages = loaders.pdf_page_count(path)
        ranges = loaders.pdf_part_ranges(total_pages, profile=profile)
        parts = []
        for start, end in ranges:
            part_key = f"{start}-{end}"
            text = self.cached_text(
                spec,
                part_key,
                "pdf",
                force=force,
                parse_fn=partial(loaders.load_pdf_part, path, start, end, profile),
                profile=profile,
            )
            parts.append(
                self.part(
                    spec,
                    key=part_key,
                    content=text,
                    metadata={"source": spec.id, "page": start, "page_range": part_key},
                )
            )
        return self.document(spec, parts)
