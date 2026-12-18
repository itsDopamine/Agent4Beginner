"""离线入库 CLI。

    uv run python -m genshin.rag.ingest --pages 1-20 --images all
    uv run python -m genshin.rag.ingest --pages 1-20 --images all --dry-run
    uv run python -m genshin.rag.ingest --pages 1-919 --images none --force

素材未变时命中缓存：不调用 MinerU、不重新切分、不重新 embedding。
服务启动时不会执行本脚本。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from urllib.parse import quote

from genshin.common.config import (
    ASSETS_DIR,
    COLLECTION_NAME,
    EMBEDDING_MODEL,
    INGEST_STATE_PATH,
)
from genshin.common.logger import logger, setup_logging
from genshin.rag import loaders, splitters
from genshin.rag.embeddings import get_embeddings
from genshin.rag.vectorstore import ensure_collection, get_client, upsert_chunks

# 百炼 text-embedding-v4 单次最多 10 条
EMBED_BATCH = 10

IMAGE_DOC_TYPES = {"3": "table", "4": "table", "5": "graph"}


def _load_state() -> dict:
    if not INGEST_STATE_PATH.exists():
        return {"embedding_model": EMBEDDING_MODEL, "sources": {}}
    try:
        state = json.loads(INGEST_STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"embedding_model": EMBEDDING_MODEL, "sources": {}}
    state.setdefault("sources", {})
    state.setdefault("embedding_model", EMBEDDING_MODEL)
    return state


def _save_state(state: dict) -> None:
    INGEST_STATE_PATH.write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _write_chunks(chunks: list[dict]) -> int:
    if not chunks:
        return 0
    embeddings = get_embeddings()
    written = 0
    for start in range(0, len(chunks), EMBED_BATCH):
        batch = chunks[start:start + EMBED_BATCH]
        vectors = embeddings.embed_documents([chunk["content"] for chunk in batch])
        written += upsert_chunks(batch, vectors)
    return written


def _parse_pages(spec: str, total: int) -> list[tuple[int, int]]:
    if spec.strip().lower() == "none":
        return []
    start_text, _, end_text = spec.partition("-")
    start = int(start_text)
    end = int(end_text or start)
    if not (1 <= start <= end <= total):
        raise ValueError(f"页码超出范围：{start}-{end}，PDF 共 {total} 页")
    return [(start, end)]


def _selected_images(spec: str) -> list:
    if spec.strip().lower() == "none":
        return []
    paths = sorted(p for p in ASSETS_DIR.iterdir() if p.suffix.lower() in loaders.IMAGE_SUFFIXES)
    if spec.strip().lower() == "all":
        return paths
    wanted = {item.strip() for item in spec.split(",")}
    return [p for p in paths if p.name.split(".")[0] in wanted]


def main() -> None:
    parser = argparse.ArgumentParser(description="原神知识库离线入库")
    parser.add_argument("--pages", default="1-20", help="PDF 页码区间，如 1-20；none 表示跳过")
    parser.add_argument("--images", default="all", help="all/none/逗号分隔的编号，如 3,5")
    parser.add_argument("--batch-size", type=int, default=20, help="PDF 一次送 MinerU 的页数")
    parser.add_argument("--force", action="store_true", help="忽略缓存强制重新解析")
    parser.add_argument("--dry-run", action="store_true", help="只打印计划，不调用外部服务")
    args = parser.parse_args()
    setup_logging()

    state = _load_state()
    if state["embedding_model"] != EMBEDDING_MODEL:
        if not args.force:
            raise SystemExit(
                f"embedding 模型已变更（{state['embedding_model']} -> {EMBEDDING_MODEL}），"
                "请设置新的 GENSHIN_COLLECTION 或使用 --force 重建"
            )
        logger.warning("embedding 模型变更，重建 collection %s", COLLECTION_NAME)
        get_client().drop_collection(collection_name=COLLECTION_NAME)
        state = {"embedding_model": EMBEDDING_MODEL, "sources": {}}

    if not args.dry_run:
        ensure_collection()

    stats = {"mineru_calls": 0, "skipped": 0, "chunks": 0, "written": 0}
    pdf_path = next((p for p in ASSETS_DIR.iterdir() if p.suffix.lower() in loaders.PDF_SUFFIXES), None)
    ranges = _parse_pages(args.pages, loaders.pdf_page_count(pdf_path)) if pdf_path else []

    if pdf_path:
        file_digest = loaders.file_sha256(pdf_path)
        source = pdf_path.name
        source_state = state["sources"].setdefault(source, {"sha256": file_digest, "batches": {}})
        if source_state.get("sha256") != file_digest:
            source_state.update({"sha256": file_digest, "batches": {}})

        for start, end in ranges:
            for batch_start in range(start, end + 1, args.batch_size):
                batch_end = min(batch_start + args.batch_size - 1, end)
                key = hashlib.sha256(
                    f"{file_digest}:{batch_start}-{batch_end}".encode("utf-8")
                ).hexdigest()
                cache_key = f"{key[:16]}_p{batch_start}_{batch_end}"
                batch_key = f"{batch_start}-{batch_end}"

                cached = loaders.load_cache(cache_key) if not args.force else None
                fully_done = source_state["batches"].get(batch_key) == key and cached is not None
                if fully_done:
                    stats["skipped"] += 1
                    logger.info("已完成，跳过 PDF %s 页 %s", source, batch_key)
                    continue

                if cached is None:
                    if args.dry_run:
                        logger.info("[dry-run] 将解析 PDF %s 页 %s", source, batch_key)
                        stats["mineru_calls"] += 1
                        continue
                    logger.info("解析 PDF %s 页 %s", source, batch_key)
                    markdown = loaders.load_pdf_pages(pdf_path, batch_start, batch_end)
                    stats["mineru_calls"] += 1
                    loaders.save_cache(cache_key, markdown)
                else:
                    # 上次 OCR 成功但在切分/入库阶段中断：复用缓存，不重复调 MinerU
                    markdown = cached
                    logger.info("复用解析缓存，跳过 MinerU：PDF %s 页 %s", source, batch_key)

                if args.dry_run:
                    logger.info("[dry-run] 将切分并写入 PDF %s 页 %s", source, batch_key)
                    continue

                chunks = splitters.split_markdown(markdown, {
                    "source": source,
                    "page": batch_start,
                    "page_range": batch_key,
                })
                stats["chunks"] += len(chunks)
                stats["written"] += _write_chunks(chunks)
                source_state["batches"][batch_key] = key
                _save_state(state)

    for image_path in _selected_images(args.images):
        source = image_path.name
        prefix = source.split(".")[0]
        doc_type = IMAGE_DOC_TYPES.get(prefix, "table")
        file_digest = loaders.file_sha256(image_path)
        previous = state["sources"].get(source, {})
        source_state = state["sources"].setdefault(source, {"sha256": file_digest})
        cached = loaders.load_cache(file_digest) if not args.force else None
        fully_done = previous.get("sha256") == file_digest and cached is not None
        if fully_done:
            stats["skipped"] += 1
            logger.info("已完成，跳过图片 %s", source)
            continue

        if cached is None:
            if args.dry_run:
                logger.info("[dry-run] 将解析图片 %s（%s）", source, doc_type)
                stats["mineru_calls"] += 1
                continue
            logger.info("解析图片 %s（%s）", source, doc_type)
            text = loaders.load_image_text(image_path, doc_type)
            stats["mineru_calls"] += 1
            loaders.save_cache(file_digest, text)
        else:
            text = cached
            logger.info("复用解析缓存，跳过外部解析：图片 %s", source)

        if args.dry_run:
            logger.info("[dry-run] 将切分并写入图片 %s", source)
            continue
        metadata = {
            "source": source,
            "page": 0,
            "asset_url": f"/api/v1/assets/{quote(source)}",
        }
        if doc_type == "table":
            chunks = splitters.split_table(text, metadata)
        else:
            chunks = splitters.split_graph(text, metadata)
        stats["chunks"] += len(chunks)
        # chunk id 由 source/类型/序号哈希得到，upsert 天然幂等；
        # 不使用按 source 过滤删除，Milvus Lite 在该表达式下会误删其他条目。
        stats["written"] += _write_chunks(chunks)
        source_state["sha256"] = file_digest
        _save_state(state)

    if not args.dry_run:
        _save_state(state)

    logger.info(
        "入库完成：MinerU 调用 %s 次，跳过 %s 项，切分 %s 块，写入 %s 条",
        stats["mineru_calls"], stats["skipped"], stats["chunks"], stats["written"],
    )


if __name__ == "__main__":
    main()
