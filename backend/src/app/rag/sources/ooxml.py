"""Office 文档适配器（docx / pptx / xlsx）：直接解析 OOXML，零新增运行时依赖。

Word/PPT/Excel 的 .docx/.pptx/.xlsx 本质都是 zip + XML，这里用标准库
zipfile / xml.etree 提取纯文本与表格，避免引入重型第三方包。
"""

from __future__ import annotations

import re
import zipfile
from xml.etree import ElementTree as ET

from app.rag.config import RagProfile
from app.rag.contracts import ParsedDocument, SourceSpec
from app.rag.sources.base import BaseAdapter, require_path

_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_S_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_REL_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"


def _markdown_table(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    width = max(len(row) for row in rows)
    padded = [row + [""] * (width - len(row)) for row in rows]
    header = "| " + " | ".join(cell.replace("|", "\\|") for cell in padded[0]) + " |"
    sep = "| " + " | ".join("---" for _ in range(width)) + " |"
    body = [
        "| " + " | ".join(cell.replace("|", "\\|").replace("\n", " ") for cell in row) + " |"
        for row in padded[1:]
    ]
    return "\n".join([header, sep, *body])


def _docx_text(path) -> str:
    with zipfile.ZipFile(path) as zf:
        root = ET.fromstring(zf.read("word/document.xml"))
    body = root.find(f"{_W_NS}body")
    if body is None:
        return ""
    lines: list[str] = []
    for child in body:
        if child.tag == f"{_W_NS}p":
            text = "".join(node.text or "" for node in child.iter(f"{_W_NS}t")).strip()
            if text:
                lines.append(text)
        elif child.tag == f"{_W_NS}tbl":
            rows = []
            for tr in child.findall(f"{_W_NS}tr"):
                cells = [
                    "".join(node.text or "" for node in tc.iter(f"{_W_NS}t")).strip()
                    for tc in tr.findall(f"{_W_NS}tc")
                ]
                rows.append(cells)
            table = _markdown_table(rows)
            if table:
                lines.append(table)
    return "\n\n".join(lines)


def _number_after(prefix: str, name: str) -> int:
    match = re.search(rf"{prefix}(\d+)\.xml", name)
    return int(match.group(1)) if match else 0


def _pptx_text(path) -> str:
    with zipfile.ZipFile(path) as zf:
        slides = [name for name in zf.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)]
        slides.sort(key=lambda n: _number_after("slide", n))
        lines: list[str] = []
        for index, name in enumerate(slides, start=1):
            root = ET.fromstring(zf.read(name))
            paragraphs = []
            for para in root.iter(f"{_A_NS}p"):
                text = "".join(node.text or "" for node in para.iter(f"{_A_NS}t")).strip()
                if text:
                    paragraphs.append(text)
            if paragraphs:
                lines.append(f"## 第 {index} 页\n" + "\n".join(paragraphs))
    return "\n\n".join(lines)


def _xlsx_text(path) -> str:
    with zipfile.ZipFile(path) as zf:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            sst = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            shared = [
                "".join(node.text or "" for node in si.iter(f"{_S_NS}t"))
                for si in sst.findall(f"{_S_NS}si")
            ]
        sheet_names: list[str] = []
        sheet_paths: list[str] = []
        if "xl/workbook.xml" in zf.namelist():
            wb = ET.fromstring(zf.read("xl/workbook.xml"))
            rels: dict[str, str] = {}
            if "xl/_rels/workbook.xml.rels" in zf.namelist():
                rel_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
                for rel in rel_root.findall(f"{_REL_NS}Relationship"):
                    target = rel.attrib.get("Target", "")
                    rels[rel.attrib.get("Id", "")] = (
                        target.lstrip("/") if target.startswith("/") else f"xl/{target}"
                    )
            for sheet in wb.iter(f"{_S_NS}sheet"):
                name = sheet.attrib.get("name", "工作表")
                rid = sheet.attrib.get(f"{_R_NS}id", "")
                sheet_target = rels.get(rid)
                if sheet_target and sheet_target in zf.namelist():
                    sheet_names.append(name)
                    sheet_paths.append(sheet_target)
        if not sheet_paths:
            sheet_paths = sorted(
                (n for n in zf.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)),
                key=lambda n: _number_after("sheet", n),
            )
            sheet_names = [f"工作表{i}" for i in range(1, len(sheet_paths) + 1)]

        blocks: list[str] = []
        for sheet_name, sheet_path in zip(sheet_names, sheet_paths, strict=True):
            root = ET.fromstring(zf.read(sheet_path))
            rows: list[list[str]] = []
            for row in root.iter(f"{_S_NS}row"):
                cells: dict[int, str] = {}
                for cell in row.findall(f"{_S_NS}c"):
                    ref = cell.attrib.get("r", "")
                    letters = re.match(r"([A-Z]+)", ref)
                    if not letters:
                        continue
                    col = 0
                    for char in letters.group(1):
                        col = col * 26 + (ord(char) - ord("A") + 1)
                    ctype = cell.attrib.get("t", "")
                    if ctype == "s":
                        value_node = cell.find(f"{_S_NS}v")
                        value = ""
                        if value_node is not None and value_node.text:
                            try:
                                value = shared[int(value_node.text)]
                            except (IndexError, ValueError):
                                value = ""
                    elif ctype == "inlineStr":
                        inline = cell.find(f"{_S_NS}is")
                        value = "".join(n.text or "" for n in inline.iter(f"{_S_NS}t")) if inline is not None else ""
                    else:
                        value_node = cell.find(f"{_S_NS}v")
                        value = (value_node.text or "") if value_node is not None else ""
                    cells[col - 1] = value.strip()
                if cells:
                    size = max(cells) + 1
                    rows.append([cells.get(i, "") for i in range(size)])
            table = _markdown_table(rows)
            if table:
                blocks.append(f"## {sheet_name}\n{table}")
    return "\n\n".join(blocks)


class _OfficeAdapter(BaseAdapter):
    reader = staticmethod(lambda path: "")
    default_doc_type = "document"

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
            parse_fn=lambda: self.reader(path),
            profile=profile,
        )
        return self.document(
            spec,
            [self.part(spec, key="full", content=text)],
            doc_type=self.default_doc_type,
        )


class DocxAdapter(_OfficeAdapter):
    kind = "docx"
    suffixes = frozenset({".docx"})
    default_doc_type = "docx"
    reader = staticmethod(_docx_text)


class PptxAdapter(_OfficeAdapter):
    kind = "pptx"
    suffixes = frozenset({".pptx"})
    default_doc_type = "pptx"
    reader = staticmethod(_pptx_text)


class XlsxAdapter(_OfficeAdapter):
    kind = "xlsx"
    suffixes = frozenset({".xlsx"})
    default_doc_type = "xlsx"
    reader = staticmethod(_xlsx_text)
