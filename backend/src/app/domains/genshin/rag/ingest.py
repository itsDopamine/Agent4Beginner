"""离线入库 CLI。

    uv run python -m app.domains.genshin.rag.ingest --dry-run
    uv run python -m app.domains.genshin.rag.ingest --parts 1
    uv run python -m app.domains.genshin.rag.ingest --parts all --images all
    uv run python -m app.domains.genshin.rag.ingest --rebuild

PDF 按 MinerU 精准解析 API 官方上限（200 页 / 200MB）自动分成 5 卷；
解析缓存与索引版本解耦：素材与切分逻辑未变时 0 次外部解析、0 次写入。
服务启动时不会执行本脚本。
"""

from __future__ import annotations

import argparse
import hashlib
import json

from app.domains.genshin.config import (
    ASSETS_DIR,
    COLLECTION_NAME,
    EMBEDDING_DIM,
    EMBEDDING_MODEL,
    INGEST_STATE_PATH,
    SCHEMA_VERSION,
)
from app.core.logging import logger, setup_logging
from app.domains.genshin.rag import loaders, splitters
from app.domains.genshin.rag.embeddings import get_embeddings
from app.domains.genshin.rag.vectorstore import (
    delete_by_ids,
    drop_collection,
    ensure_collection,
    make_chunk_id,
    upsert_chunks,
)

# 百炼 text-embedding-v4 官方单次最多 10 条
EMBED_BATCH = 10

IMAGE_DOC_TYPES = {"3": "table", "4": "table", "5": "graph"}


def _empty_state() -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "embedding_model": EMBEDDING_MODEL,
        "sources": {},
    }


def _load_state() -> dict:
    if not INGEST_STATE_PATH.exists():
        return _empty_state()
    try:
        state = json.loads(INGEST_STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _empty_state()
    if (
        state.get("schema_version") != SCHEMA_VERSION
        or state.get("embedding_model") != EMBEDDING_MODEL
    ):
        logger.warning("入库状态版本或 embedding 模型不匹配，按空状态重新开始")
        return _empty_state()
    state.setdefault("sources", {})
    return state


def _save_state(state: dict) -> None:
    INGEST_STATE_PATH.write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _index_version() -> str:
    raw = f"{splitters.SPLITTER_VERSION}:{EMBEDDING_MODEL}:{EMBEDDING_DIM}:{SCHEMA_VERSION}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _collect_ids(source_state: dict) -> list[str]:
    ids: list[str] = []
    for part in (source_state.get("parts") or {}).values():
        ids.extend(part.get("chunk_ids") or [])
    ids.extend(source_state.get("chunk_ids") or [])
    return ids


def _write_chunks(chunks: list[dict]) -> tuple[list[str], int]:
    if not chunks:
        return [], 0
    embeddings = get_embeddings()
    row_ids = [make_chunk_id(chunk) for chunk in chunks]
    written = 0
    for start in range(0, len(chunks), EMBED_BATCH):
        batch = chunks[start:start + EMBED_BATCH]
        vectors = embeddings.embed_documents([chunk["content"] for chunk in batch])
        written += upsert_chunks(batch, vectors)
    return row_ids, written


def _parse_parts_spec(spec: str, part_count: int) -> list[int]:
    value = (spec or "").strip().lower()
    if value in ("", "all"):
        return list(range(1, part_count + 1))
    if value == "none":
        return []
    selected: set[int] = set()
    try:
        for token in value.split(","):
            token = token.strip()
            if "-" in token:
                start_text, end_text = token.split("-", 1)
                start, end = int(start_text), int(end_text)
                if not (1 <= start <= end <= part_count):
                    raise ValueError
                selected.update(range(start, end + 1))
            else:
                number = int(token)
                if not (1 <= number <= part_count):
                    raise ValueError
                selected.add(number)
    except ValueError as exc:
        raise ValueError(f"分卷编号无效: {spec!r}，PDF 共 {part_count} 卷") from exc
    return sorted(selected)


def _selected_images(spec: str) -> list:
    if spec.strip().lower() == "none":
        return []
    paths = sorted(p for p in ASSETS_DIR.iterdir() if p.suffix.lower() in loaders.IMAGE_SUFFIXES)
    if spec.strip().lower() == "all":
        return paths
    wanted = {item.strip() for item in spec.split(",")}
    return [p for p in paths if p.name.split(".")[0] in wanted]


def _prepare_source(
    state: dict,
    source: str,
    file_digest: str,
    doc_type: str,
    *,
    dry_run: bool,
    stats: dict,
) -> dict:
    """读取来源状态；文件内容变化时清理旧向量并重置。"""
    old_state = state["sources"].get(source) or {}
    if old_state.get("sha256") not in (None, file_digest):
        old_ids = _collect_ids(old_state)
        if old_ids:
            if dry_run:
                logger.info("[dry-run] 将清理旧向量 %s 条：%s", len(old_ids), source)
            else:
                stats["deleted"] += delete_by_ids(old_ids)
        logger.info("素材内容变化，清理旧状态：%s", source)
        old_state = {}
    source_state = {
        "sha256": file_digest,
        "doc_type": doc_type,
        "parser_version": loaders.PARSER_VERSION,
        "parts": dict(old_state.get("parts") or {}),
    }
    state["sources"][source] = source_state
    return source_state


def _cached_text(parse_key: str, doc_type: str, force: bool) -> str | None:
    if force:
        return None
    cached = loaders.load_cache(parse_key)
    if cached is not None and not loaders.is_valid_parse(cached, doc_type):
        logger.warning("解析缓存无效，将重新解析（%s）", parse_key[:16])
        return None
    return cached


def _index_part(
    state: dict,
    source_state: dict,
    part_key: str,
    parse_key: str,
    index_version: str,
    chunks: list[dict],
    stats: dict,
    *,
    dry_run: bool,
) -> None:
    if not chunks:
        raise ValueError(f"切分结果为 0 块：{part_key}")
    new_ids, written = _write_chunks(chunks)
    previous = (source_state.get("parts") or {}).get(part_key) or {}
    new_id_set = set(new_ids)
    stale = [item for item in (previous.get("chunk_ids") or []) if item not in new_id_set]
    deleted = delete_by_ids(stale) if stale else 0
    stats["chunks"] += len(chunks)
    stats["written"] += written
    stats["deleted"] += deleted
    source_state.setdefault("parts", {})[part_key] = {
        "parse_key": parse_key,
        "index_version": index_version,
        "indexed": True,
        "chunks": len(chunks),
        "chunk_ids": new_ids,
    }
    _save_state(state)


def main() -> None:
    parser = argparse.ArgumentParser(description="原神知识库离线入库")
    parser.add_argument("--parts", default="all", help="PDF 分卷：all/none/1/1-3/1,3")
    parser.add_argument("--images", default="all", help="all/none/逗号分隔的编号，如 3,5")
    parser.add_argument("--force", action="store_true", help="忽略解析缓存强制重新解析")
    parser.add_argument("--rebuild", action="store_true", help="清空 collection 与状态后重建")
    parser.add_argument("--dry-run", action="store_true", help="只打印计划，不调用外部服务")
    args = parser.parse_args()
    setup_logging()

    stats = {"parse_calls": 0, "skipped": 0, "chunks": 0, "written": 0, "deleted": 0, "failed": 0}
    failures: list[str] = []

    state = _load_state()
    index_version = _index_version()

    if args.rebuild:
        if args.dry_run:
            logger.info("[dry-run] 将重建 collection %s 并清空入库状态", COLLECTION_NAME)
        else:
            if drop_collection():
                logger.info("已删除旧 collection %s", COLLECTION_NAME)
            state = _empty_state()
            _save_state(state)

    if not args.dry_run:
        ensure_collection()

    pdf_path = next((p for p in ASSETS_DIR.iterdir() if p.suffix.lower() in loaders.PDF_SUFFIXES), None)
    if pdf_path:
        source = pdf_path.name
        file_digest = loaders.file_sha256(pdf_path)
        source_state = _prepare_source(
            state, source, file_digest, "pdf", dry_run=args.dry_run, stats=stats
        )
        total_pages = loaders.pdf_page_count(pdf_path)
        ranges = loaders.pdf_part_ranges(total_pages)
        try:
            selected_parts = _parse_parts_spec(args.parts, len(ranges))
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
        logger.info(
            "PDF 共 %s 页，按官方 ≤200 页上限划分 %s 卷：%s",
            total_pages,
            len(ranges),
            ", ".join(f"{start}-{end}" for start, end in ranges),
        )

        for part_no in selected_parts:
            start, end = ranges[part_no - 1]
            part_key = f"{start}-{end}"
            parse_key = loaders.parse_cache_key(file_digest, part_key, "pdf")
            previous = (source_state.get("parts") or {}).get(part_key) or {}
            cached = _cached_text(parse_key, "pdf", args.force)
            done = (
                cached is not None
                and not args.force
                and previous.get("parse_key") == parse_key
                and previous.get("index_version") == index_version
                and previous.get("indexed")
            )
            if done:
                stats["skipped"] += 1
                logger.info("已完成，跳过 PDF %s 分卷 %s", source, part_key)
                continue

            if cached is None:
                if args.dry_run:
                    logger.info(
                        "[dry-run] 将调用 MinerU 解析 PDF %s 分卷 %s（%s-%s 页）",
                        source, part_key, start, end,
                    )
                    stats["parse_calls"] += 1
                    continue
                logger.info("调用 MinerU 解析 PDF %s 分卷 %s（%s-%s 页）", source, part_key, start, end)
                try:
                    markdown = loaders.load_pdf_part(pdf_path, start, end)
                except Exception as exc:
                    logger.error("解析失败 PDF %s 分卷 %s: %s", source, part_key, exc)
                    failures.append(f"{source} 分卷 {part_key}")
                    stats["failed"] += 1
                    continue
                stats["parse_calls"] += 1
                if not loaders.is_valid_parse(markdown, "pdf"):
                    logger.error("解析结果无效 PDF %s 分卷 %s", source, part_key)
                    failures.append(f"{source} 分卷 {part_key}(无效)")
                    stats["failed"] += 1
                    continue
                loaders.save_cache(parse_key, markdown)
            else:
                markdown = cached
                logger.info("复用解析缓存，跳过 MinerU：PDF %s 分卷 %s", source, part_key)

            if args.dry_run:
                logger.info("[dry-run] 将切分并写入 PDF %s 分卷 %s", source, part_key)
                continue

            try:
                chunks = splitters.split_markdown(
                    markdown, {"source": source, "page": start, "page_range": part_key}
                )
                _index_part(
                    state, source_state, part_key, parse_key, index_version, chunks, stats,
                    dry_run=args.dry_run,
                )
            except Exception as exc:
                logger.error("写入失败 PDF %s 分卷 %s: %s", source, part_key, exc)
                failures.append(f"{source} 分卷 {part_key}(写入)")
                stats["failed"] += 1

    for image_path in _selected_images(args.images):
        source = image_path.name
        prefix = source.split(".")[0]
        doc_type = IMAGE_DOC_TYPES.get(prefix, "table")
        file_digest = loaders.file_sha256(image_path)
        source_state = _prepare_source(
            state, source, file_digest, doc_type, dry_run=args.dry_run, stats=stats
        )
        part_key = "image"
        parse_key = loaders.parse_cache_key(file_digest, part_key, doc_type)
        previous = (source_state.get("parts") or {}).get(part_key) or {}
        cached = _cached_text(parse_key, doc_type, args.force)
        done = (
            cached is not None
            and not args.force
            and previous.get("parse_key") == parse_key
            and previous.get("index_version") == index_version
            and previous.get("indexed")
        )
        if done:
            stats["skipped"] += 1
            logger.info("已完成，跳过图片 %s", source)
            continue

        if cached is None:
            if args.dry_run:
                logger.info("[dry-run] 将解析图片 %s（%s）", source, doc_type)
                stats["parse_calls"] += 1
                continue
            logger.info("解析图片 %s（%s）", source, doc_type)
            try:
                text = loaders.load_image_text(image_path, doc_type)
            except Exception as exc:
                logger.error("解析失败图片 %s: %s", source, exc)
                failures.append(f"{source}(解析)")
                stats["failed"] += 1
                continue
            stats["parse_calls"] += 1
            if not loaders.is_valid_parse(text, doc_type):
                logger.error("解析结果无效图片 %s", source)
                failures.append(f"{source}(无效)")
                stats["failed"] += 1
                continue
            loaders.save_cache(parse_key, text)
        else:
            text = cached
            logger.info("复用解析缓存，跳过外部解析：图片 %s", source)

        if args.dry_run:
            logger.info("[dry-run] 将切分并写入图片 %s", source)
            continue

        metadata = {"source": source, "page": 0}
        try:
            if doc_type == "table":
                chunks = splitters.split_table(text, metadata)
            else:
                chunks = splitters.split_graph(text, metadata)
            _index_part(
                state, source_state, part_key, parse_key, index_version, chunks, stats,
                dry_run=args.dry_run,
            )
        except Exception as exc:
            logger.error("写入失败图片 %s: %s", source, exc)
            failures.append(f"{source}(写入)")
            stats["failed"] += 1

    if not args.dry_run:
        _save_state(state)

    logger.info(
        "入库完成：外部解析 %s 次，跳过 %s 项，切分 %s 块，写入 %s 条，清理旧块 %s 条，失败 %s 项",
        stats["parse_calls"], stats["skipped"], stats["chunks"],
        stats["written"], stats["deleted"], stats["failed"],
    )
    if failures:
        logger.error("失败项：%s", "；".join(failures))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
