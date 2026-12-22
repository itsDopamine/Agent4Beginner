"""RAG 更新策略层。

全量与增量是两条独立路径：
- 增量读取 ingest_state.json，按指纹识别新增/变更/删除，只处理变化来源；
- 全量不读旧状态，写入目标 collection 后切换 active_collection（蓝绿切换）。

CLI 与未来 HTTP 接口共用本模块；dry-run 不调用解析、embedding 或向量库写入。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from app.core.logging import logger
from app.rag import loaders, splitters
from app.rag.config import RagProfile, default_profile
from app.rag.contracts import (
    ParsedDocument,
    SourceSpec,
    UpdateResult,
)
from app.rag.embeddings import get_embeddings
from app.rag.manifest import load_specs
from app.rag.sources import get_adapter
from app.rag.vectorstore import (
    delete_by_ids,
    drop_collection,
    ensure_collection,
    get_active_collection,
    make_chunk_id,
    reload_client,
    set_active_collection,
    upsert_chunks,
)

EMBED_BATCH = 10


class RebuildRequired(RuntimeError):
    """入库状态版本不匹配：必须走全量重建，不能静默清空状态。"""


class UpdateFailed(RuntimeError):
    """更新过程中有来源失败；携带部分完成的统计信息。"""

    def __init__(self, result: UpdateResult) -> None:
        self.result = result
        super().__init__("RAG 更新失败：" + "；".join(result.failures))


def empty_state(splitter_version: int, profile: RagProfile | None = None) -> dict:
    p = profile or default_profile()
    return {
        "schema_version": p.schema_version,
        "embedding_model": p.embedding_model,
        "splitter_version": splitter_version,
        "sources": {},
    }


def load_state(
    path: Path,
    splitter_version: int,
    profile: RagProfile | None = None,
) -> dict:
    p = profile or default_profile()
    if not path.exists():
        return empty_state(splitter_version, p)
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RebuildRequired(
            f"入库状态文件无法读取：{path}（{exc}）；请使用 --mode full 重建"
        ) from exc

    schema = state.get("schema_version")
    embedding = state.get("embedding_model")
    stored_splitter = state.get("splitter_version")
    if schema != p.schema_version:
        raise RebuildRequired(
            f"入库状态 schema_version={schema}，当前={p.schema_version}；"
            "请使用 --mode full 重建"
        )
    if embedding != p.embedding_model:
        raise RebuildRequired(
            f"入库状态 embedding_model={embedding}，当前={p.embedding_model}；"
            "请使用 --mode full 重建"
        )
    if stored_splitter is not None and stored_splitter != splitter_version:
        raise RebuildRequired(
            f"入库状态 splitter_version={stored_splitter}，当前={splitter_version}；"
            "请使用 --mode full 重建"
        )
    state.setdefault("sources", {})
    return state


def save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def index_version(splitter_version: int, profile: RagProfile | None = None) -> str:
    p = profile or default_profile()
    raw = f"{splitter_version}:{p.embedding_model}:{p.embedding_dim}:{p.schema_version}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _collect_ids(source_state: dict) -> list[str]:
    ids: list[str] = []
    for part in (source_state.get("parts") or {}).values():
        ids.extend(part.get("chunk_ids") or [])
    ids.extend(source_state.get("chunk_ids") or [])
    return ids


def _source_fingerprint(source_state: dict) -> str:
    return str(source_state.get("fingerprint") or source_state.get("sha256") or "")


def _content_fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _new_source_state(spec: SourceSpec, parsed: ParsedDocument) -> dict:
    # sha256 保留旧字段名，兼容既有 /rag/status 与 v2 状态读取方。
    return {
        "kind": spec.kind,
        "doc_type": parsed.doc_type,
        "fingerprint": parsed.fingerprint,
        "sha256": parsed.fingerprint,
        "parser_version": loaders.PARSER_VERSION,
        "parts": {},
    }


class RagUpdateService:
    """统一调度器：CLI 与 HTTP 都只依赖这个类，不直接碰适配器或向量库细节。"""

    def __init__(
        self,
        *,
        profile: RagProfile | None = None,
        manifest_path: Path | str | None = None,
        assets_dir: Path | str | None = None,
        state_path: Path | str | None = None,
        splitter_version: int | None = None,
    ) -> None:
        self.profile = profile or default_profile()
        self.manifest_path = manifest_path
        self.assets_dir = assets_dir
        self.state_path = Path(state_path) if state_path else self.profile.state_path
        self.splitter_version = (
            splitter_version
            if splitter_version is not None
            else self.profile.splitter_version
        )

    def specs(self, only_ids: set[str] | None = None) -> list[SourceSpec]:
        specs = load_specs(self.manifest_path, self.assets_dir, profile=self.profile)
        if only_ids is not None:
            specs = [spec for spec in specs if spec.id in only_ids]
        return specs

    @property
    def version(self) -> str:
        return index_version(self.splitter_version, self.profile)

    def update(
        self,
        mode: str,
        *,
        dry_run: bool = False,
        force: bool = False,
        target_collection: str | None = None,
        part_keys: set[str] | None = None,
        only_ids: set[str] | None = None,
        activate: bool = True,
    ) -> UpdateResult:
        if mode not in ("incremental", "full"):
            raise ValueError(f"不支持的更新模式：{mode}")
        specs = self.specs(only_ids)
        if part_keys is not None:
            specs = [
                spec
                for spec in specs
                if spec.kind != "pdf"
                or any(key in part_keys for key in self._pdf_part_keys(spec))
            ]
        strategy: IncrementalStrategy | FullStrategy = (
            IncrementalStrategy(self) if mode == "incremental" else FullStrategy(self)
        )
        return strategy.run(
            specs,
            dry_run=dry_run,
            force=force,
            target_collection=target_collection,
            part_keys=part_keys,
            only_ids=only_ids,
            activate=activate,
        )

    def _pdf_part_keys(self, spec: SourceSpec) -> set[str]:
        if spec.kind != "pdf":
            return set()
        path = spec.path
        if path is None or not path.is_file():
            return set()
        return {
            f"{start}-{end}"
            for start, end in loaders.pdf_part_ranges(
                loaders.pdf_page_count(path), profile=self.profile
            )
        }

    def _chunks_for(self, parsed: ParsedDocument, part) -> list[dict]:
        metadata = {"source": parsed.source_id, "doc_type": parsed.doc_type, **part.metadata}
        metadata["source"] = parsed.source_id
        metadata.setdefault("page", 0)

        if parsed.doc_type == "pdf":
            chunks = splitters.split_markdown(part.content, metadata)
        elif parsed.doc_type == "table":
            chunks = splitters.split_table(part.content, metadata)
        elif parsed.doc_type == "graph":
            chunks = splitters.split_graph(part.content, metadata)
        else:
            chunks = splitters.split_text(part.content, metadata, parsed.doc_type)

        if len(parsed.parts) > 1:
            for index, chunk in enumerate(chunks):
                chunk["id"] = f"{parsed.source_id}:{parsed.doc_type}:{part.key}:{index}"
                chunk["chunk_index"] = index
        for chunk in chunks:
            chunk["source"] = parsed.source_id
            chunk["doc_type"] = parsed.doc_type
        if not chunks:
            raise ValueError(f"切分结果为 0 块：{parsed.source_id} / {part.key}")
        return chunks

    def _write(self, chunks: list[dict], collection: str) -> int:
        embeddings = get_embeddings(self.profile)
        written = 0
        for start in range(0, len(chunks), EMBED_BATCH):
            batch = chunks[start:start + EMBED_BATCH]
            vectors = embeddings.embed_documents([chunk["content"] for chunk in batch])
            written += upsert_chunks(
                batch, vectors, collection_name=collection, profile=self.profile
            )
        return written

    def _delete(self, ids: list[str], collection: str) -> int:
        return (
            delete_by_ids(ids, collection_name=collection, profile=self.profile)
            if ids
            else 0
        )

    def _index_document(
        self,
        *,
        state: dict,
        spec: SourceSpec,
        parsed: ParsedDocument,
        old: dict,
        version: str,
        collection: str,
        force: bool,
        dry_run: bool,
        result: UpdateResult,
    ) -> dict:
        old_parts = old.get("parts") or {}
        new_parts: dict[str, dict] = {}

        for part in parsed.parts:
            part_fp = _content_fingerprint(part.content)
            previous = old_parts.get(part.key) or {}
            done = (
                not force
                and previous.get("fingerprint") == part_fp
                and previous.get("index_version") == version
                and bool(previous.get("indexed"))
            )
            if done:
                new_parts[part.key] = previous
                continue

            chunks = self._chunks_for(parsed, part)
            ids = [make_chunk_id(chunk) for chunk in chunks]
            stale = [item for item in (previous.get("chunk_ids") or []) if item not in set(ids)]
            deleted = 0 if dry_run else self._delete(stale, collection)
            written = 0 if dry_run else self._write(chunks, collection)

            result.chunks += len(chunks)
            result.written += written
            result.deleted += deleted
            new_parts[part.key] = {
                "fingerprint": part_fp,
                "parse_key": f"adapter:{spec.kind}:{part_fp}",
                "index_version": version,
                "indexed": True,
                "chunks": len(chunks),
                "chunk_ids": ids,
            }

        for key, previous in old_parts.items():
            if key in new_parts:
                continue
            ids = list(previous.get("chunk_ids") or [])
            result.deleted += 0 if dry_run else self._delete(ids, collection)

        source_state = _new_source_state(spec, parsed)
        source_state["parts"] = new_parts
        state["sources"][spec.id] = source_state
        return source_state

    def _source_current(self, source_state: dict, fingerprint: str, version: str) -> bool:
        if not source_state or not fingerprint:
            return False
        if _source_fingerprint(source_state) != fingerprint:
            return False
        parts = source_state.get("parts") or {}
        if not parts:
            return (
                bool(source_state.get("indexed"))
                and source_state.get("index_version") == version
            )
        return all(
            bool(part.get("indexed")) and part.get("index_version") == version
            for part in parts.values()
        )


class IncrementalStrategy:
    """增量路径：只解析新增/变更来源，删除消失来源，缓存命中不重复向量化。"""

    mode = "incremental"

    def __init__(self, service: RagUpdateService) -> None:
        self.service = service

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
    ) -> UpdateResult:
        del activate  # 增量始终写入当前活跃 collection
        profile = self.service.profile
        result = UpdateResult(
            mode=self.mode, total=len(specs), dry_run=dry_run, rag_id=profile.rag_id
        )
        state = load_state(self.service.state_path, self.service.splitter_version, profile)
        collection = target_collection or get_active_collection(profile)
        result.collection = collection
        version = self.service.version
        declared: set[str] = set()

        for spec in specs:
            declared.add(spec.id)
            adapter = get_adapter(spec.kind)
            try:
                quick_fp = adapter.fingerprint(spec)
                old = state["sources"].get(spec.id) or {}
                was_new = not old

                if getattr(adapter, "refresh_required", False):
                    if dry_run:
                        result.notes.append(f"{spec.id}：网页需联网检查正文变化（dry-run 未抓取）")
                        result.unchanged += 1
                        continue
                    parsed = adapter.parse(spec, force=force, profile=profile)
                    if self.service._source_current(old, parsed.fingerprint, version) and not force:
                        result.unchanged += 1
                        continue
                else:
                    if self.service._source_current(old, quick_fp, version) and not force:
                        result.unchanged += 1
                        continue
                    if _source_fingerprint(old) and _source_fingerprint(old) != quick_fp:
                        result.deleted += 0 if dry_run else self.service._delete(
                            _collect_ids(old), collection
                        )
                        old = {}
                    parsed = adapter.parse(spec, force=force, profile=profile)

                if part_keys is not None and spec.kind == "pdf":
                    parsed.parts = [
                        part for part in parsed.parts if part.key in part_keys
                    ]
                    if not parsed.parts:
                        result.unchanged += 1
                        continue

                self.service._index_document(
                    state=state,
                    spec=spec,
                    parsed=parsed,
                    old=old,
                    version=version,
                    collection=collection,
                    force=force,
                    dry_run=dry_run,
                    result=result,
                )
                if was_new:
                    result.added += 1
                else:
                    result.updated += 1
            except Exception as exc:  # 单条素材失败不阻断其余来源
                logger.error("RAG 素材更新失败 %s: %s", spec.id, exc)
                result.failures.append(f"{spec.id}: {exc}")

        if not only_ids:
            for source_id in list(state["sources"]):
                if source_id in declared:
                    continue
                stale = state["sources"].pop(source_id)
                result.deleted += 0 if dry_run else self.service._delete(
                    _collect_ids(stale), collection
                )
                result.removed += 1

        if not dry_run:
            save_state(self.service.state_path, state)
        return result


class FullStrategy:
    """全量路径：忽略旧状态，写入目标 collection，成功后切换活跃指针。"""

    mode = "full"

    def __init__(self, service: RagUpdateService) -> None:
        self.service = service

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
    ) -> UpdateResult:
        del only_ids  # 全量始终重建全部已声明来源
        profile = self.service.profile
        result = UpdateResult(
            mode=self.mode, total=len(specs), dry_run=dry_run, rag_id=profile.rag_id
        )
        previous = get_active_collection(profile)
        target = target_collection or previous
        result.collection = target

        if dry_run:
            result.notes.append(
                f"将全量重建 collection {target}（当前活跃 {previous}）"
                + ("，完成后切换活跃指针" if target != previous else "")
            )
            result.notes.extend(f"将写入素材：{spec.id}" for spec in specs)
            return result

        drop_collection(collection_name=target, profile=profile)
        ensure_collection(collection_name=target, profile=profile)

        state = empty_state(self.service.splitter_version, profile)
        version = self.service.version
        for spec in specs:
            adapter = get_adapter(spec.kind)
            try:
                parsed = adapter.parse(spec, force=force, profile=profile)
                if part_keys is not None and spec.kind == "pdf":
                    parsed.parts = [
                        part for part in parsed.parts if part.key in part_keys
                    ]
                    if not parsed.parts:
                        result.failures.append(f"{spec.id}: 未匹配到指定分卷")
                        continue
                self.service._index_document(
                    state=state,
                    spec=spec,
                    parsed=parsed,
                    old={},
                    version=version,
                    collection=target,
                    force=force,
                    dry_run=False,
                    result=result,
                )
                result.added += 1
            except Exception as exc:
                logger.error("RAG 全量写入失败 %s: %s", spec.id, exc)
                result.failures.append(f"{spec.id}: {exc}")

        save_state(self.service.state_path, state)
        if activate:
            set_active_collection(target, profile)
            reload_client(profile)
            result.notes.append(f"活跃 collection 已切换为 {target}")
        return result


__all__ = [
    "FullStrategy",
    "IncrementalStrategy",
    "RagUpdateService",
    "RebuildRequired",
    "UpdateFailed",
    "empty_state",
    "index_version",
    "load_state",
    "save_state",
]
