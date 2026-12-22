"""图片适配器：表格图走 MinerU，关系图走多模态模型；类型由 manifest 声明。"""

from __future__ import annotations

from app.rag import loaders
from app.rag.config import RagProfile
from app.rag.contracts import ParsedDocument, SourceSpec
from app.rag.sources.base import BaseAdapter, require_path


class ImageAdapter(BaseAdapter):
    kind = "image"
    suffixes = loaders.IMAGE_SUFFIXES
    default_doc_type = "table"

    def parse(
        self,
        spec: SourceSpec,
        *,
        force: bool = False,
        profile: RagProfile | None = None,
    ) -> ParsedDocument:
        path = require_path(spec)
        doc_type = spec.doc_type if spec.doc_type in ("table", "graph") else self.default_doc_type
        text = self.cached_text(
            spec,
            "image",
            doc_type,
            force=force,
            parse_fn=lambda: loaders.load_image_text(path, doc_type, profile),
            profile=profile,
        )
        return self.document(
            spec,
            [self.part(spec, key="image", content=text, metadata={"page": 0})],
            doc_type=doc_type,
        )
