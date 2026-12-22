"""网页 URL 适配器：抓取页面正文并清洗为纯文本，支持通过 manifest 声明。"""

from __future__ import annotations

import hashlib
from html.parser import HTMLParser
from urllib.parse import urlsplit

import httpx

from app.rag import loaders
from app.rag.config import RagProfile
from app.rag.contracts import ParsedDocument, SourceSpec
from app.rag.sources.base import BaseAdapter

MAX_HTML_BYTES = 2 * 1024 * 1024
_URL_TIMEOUT = 15.0
_SKIP_TAGS = {"script", "style", "noscript", "svg"}


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title: list[str] = []
        self.body: list[str] = []
        self._skip_depth = 0
        self._in_title = False

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
        elif tag == "title":
            self._in_title = True
        elif tag in ("p", "div", "br", "li", "h1", "h2", "h3", "tr", "section"):
            self.body.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
        elif tag == "title":
            self._in_title = False
        elif tag in ("p", "div", "li", "h1", "h2", "h3", "tr", "section"):
            self.body.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        if self._in_title:
            self.title.append(data.strip())
        self.body.append(data)

    def text(self) -> str:
        title = " ".join(self.title).strip()
        content = loaders.clean_text("".join(self.body))
        return f"# {title}\n\n{content}" if title else content


class UrlAdapter(BaseAdapter):
    kind = "url"
    suffixes = frozenset()  # URL 只由 manifest 声明，不靠文件后缀发现
    default_doc_type = "web"
    refresh_required = True

    def fingerprint(self, spec: SourceSpec) -> str:
        # 不联网做指纹：每次更新都重新抓取，网页内容变化自然被检测。
        return hashlib.sha256((spec.url or spec.id).encode("utf-8")).hexdigest()

    def parse(
        self,
        spec: SourceSpec,
        *,
        force: bool = False,
        profile: RagProfile | None = None,
    ) -> ParsedDocument:
        del force, profile
        if not spec.url:
            raise ValueError(f"URL 来源缺少 url 字段：{spec.id}")
        parts = urlsplit(spec.url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise ValueError(f"不支持的 URL：{spec.url}")
        # 网页内容会随时变化，不使用本地解析缓存：每次更新重新抓取，
        # 以正文 SHA-256 作为指纹，内容未变时增量策略仍会跳过重复向量化。
        text = loaders.clean_text(self._fetch(spec.url))
        if not loaders.is_valid_parse(text, self.default_doc_type):
            raise ValueError(f"网页正文提取结果无效：{spec.url}")
        return self.document(
            spec,
            [self.part(spec, key="page", content=text, metadata={"url": spec.url})],
            doc_type=self.default_doc_type,
            fingerprint=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        )

    @staticmethod
    def _fetch(url: str) -> str:
        with httpx.Client(timeout=_URL_TIMEOUT, follow_redirects=True) as client:
            with client.stream("GET", url) as response:
                response.raise_for_status()
                chunks: list[bytes] = []
                size = 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > MAX_HTML_BYTES:
                        raise ValueError(f"网页内容超过 {MAX_HTML_BYTES} 字节上限：{url}")
                    chunks.append(chunk)
        extractor = _TextExtractor()
        extractor.feed(b"".join(chunks).decode("utf-8", errors="replace"))
        return extractor.text()
