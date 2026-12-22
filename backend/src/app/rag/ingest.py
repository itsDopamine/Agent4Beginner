"""离线入库 CLI（解耦后的薄封装）。

    uv run python -m app.rag.ingest --rag-id genshin --dry-run
    uv run python -m app.rag.ingest --rag-id recipe --mode incremental
    uv run python -m app.rag.ingest --mode full --collection genshin_lore_v2
    uv run python -m app.rag.ingest --assets-dir F:/lore/assets --mode full

素材来源由 manifest.json 或素材目录自动发现，具体格式由 SourceAdapter 处理；
本脚本只负责参数解析、旧参数兼容和调度 RagUpdateService。服务启动不执行本脚本。
"""

from __future__ import annotations

import argparse

from app.core.logging import logger, setup_logging
from app.rag.config import get_profile
from app.rag.updater import (
    RagUpdateService,
    RebuildRequired,
    UpdateFailed,
)


def _parse_parts(spec: str, available: list[str]) -> set[str]:
    """把旧的 1/1-3/1,3 分卷编号映射到当前 PDF 的实际 part_key。"""
    value = (spec or "").strip().lower()
    if value in ("", "all"):
        return set(available)
    if value == "none":
        return set()
    selected: set[int] = set()
    try:
        for token in value.split(","):
            token = token.strip()
            if "-" in token:
                start_text, end_text = token.split("-", 1)
                start, end = int(start_text), int(end_text)
                if not (1 <= start <= end <= len(available)):
                    raise ValueError
                selected.update(range(start, end + 1))
            else:
                number = int(token)
                if not (1 <= number <= len(available)):
                    raise ValueError
                selected.add(number)
    except ValueError as exc:
        raise ValueError(f"分卷编号无效: {spec!r}，当前 PDF 共 {len(available)} 卷") from exc
    return {available[number - 1] for number in selected}


def _selected_specs(service: RagUpdateService, parts: str, images: str):
    specs = service.specs()
    all_ids = {spec.id for spec in specs}
    available_parts: list[str] = []
    for spec in specs:
        if spec.kind == "pdf":
            available_parts.extend(service._pdf_part_keys(spec))
    available_parts = sorted(set(available_parts))
    part_keys = _parse_parts(parts, available_parts) if specs else set()

    image_ids = {spec.id for spec in specs if spec.kind == "image"}
    image_spec = (images or "").strip().lower()
    if image_spec == "none":
        selected_images: set[str] = set()
    elif image_spec in ("", "all"):
        selected_images = image_ids
    else:
        wanted = {item.strip() for item in image_spec.split(",")}
        selected_images = {
            spec.id
            for spec in specs
            if spec.kind == "image"
            and spec.path is not None
            and spec.path.stem.split(".")[0] in wanted
        }

    selected = []
    for spec in specs:
        if spec.kind == "image":
            if spec.id in selected_images:
                selected.append(spec)
        elif spec.kind == "pdf":
            if part_keys:
                selected.append(spec)
        else:
            selected.append(spec)
    return selected, part_keys, {spec.id for spec in selected} != all_ids


def main() -> None:
    parser = argparse.ArgumentParser(description="RAG 知识库离线入库")
    parser.add_argument("--rag-id", default="genshin", help="目标知识库实例（RAG_PROFILES 中声明）")
    parser.add_argument("--mode", choices=("incremental", "full"), default="incremental")
    parser.add_argument("--assets-dir", help="覆盖素材目录（相对路径以 backend/ 为基准）")
    parser.add_argument("--manifest", help="覆盖 manifest.json 路径")
    parser.add_argument("--state", help="覆盖 ingest_state.json 路径")
    parser.add_argument("--collection", help="全量更新目标 collection（蓝绿切换）")
    parser.add_argument("--no-activate", action="store_true", help="全量写入后不切换活跃 collection")
    parser.add_argument("--parts", default="all", help="兼容旧参数：PDF 分卷 all/none/1/1-3/1,3")
    parser.add_argument("--images", default="all", help="兼容旧参数：all/none/逗号分隔的图片编号")
    parser.add_argument("--force", action="store_true", help="忽略解析缓存强制重新解析")
    parser.add_argument("--rebuild", action="store_true", help="兼容旧参数：等价于 --mode full")
    parser.add_argument("--dry-run", action="store_true", help="只打印计划，不调用外部服务")
    args = parser.parse_args()
    setup_logging()

    mode = "full" if args.rebuild else args.mode
    try:
        profile = get_profile(args.rag_id)
    except KeyError as exc:
        raise SystemExit(str(exc)) from exc
    result = None
    service = RagUpdateService(
        profile=profile,
        manifest_path=args.manifest,
        assets_dir=args.assets_dir,
        state_path=args.state,
    )
    try:
        specs, part_keys, restricted = _selected_specs(service, args.parts, args.images)
        if not specs:
            logger.warning("没有匹配到任何素材，未执行更新")
            return
        result = service.update(
            mode,
            dry_run=args.dry_run,
            force=args.force,
            target_collection=args.collection,
            part_keys=part_keys,
            only_ids={spec.id for spec in specs} if restricted else None,
            activate=not args.no_activate,
        )
    except RebuildRequired as exc:
        raise SystemExit(str(exc)) from exc
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    except UpdateFailed as exc:
        result = exc.result

    for note in result.notes:
        logger.info(note)
    logger.info(
        "入库完成：模式=%s collection=%s 总数=%s 新增=%s 更新=%s 未变=%s "
        "删除来源=%s 切块=%s 写入=%s 清理旧块=%s 失败=%s",
        result.mode, result.collection, result.total, result.added, result.updated,
        result.unchanged, result.removed, result.chunks, result.written,
        result.deleted, len(result.failures),
    )
    if result.failures:
        logger.error("失败项：%s", "；".join(result.failures))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
