"""RAG 素材声明层。

优先读取 manifest.json；没有清单时递归扫描素材目录并按后缀自动路由。
清单是可移植的声明：相对路径以 profile.assets_dir 为基准，找不到时再以
清单文件所在目录为基准，因此移动素材目录不需要改代码。
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from app.core.config import BACKEND_ROOT
from app.rag.config import RagProfile, default_profile
from app.rag.contracts import SourceSpec
from app.rag.sources import (
    get_adapter,
    kind_for_suffix,
    load_external,
)

MANIFEST_VERSION = 1
LEGACY_IMAGE_DOC_TYPES = {"3": "table", "4": "table", "5": "graph"}


def _resolve_path(raw: str, manifest_path: Path, assets_dir: Path) -> Path:
    path = Path(raw).expanduser()
    if path.is_absolute():
        return path
    asset_candidate = assets_dir / path
    if asset_candidate.exists():
        return asset_candidate
    manifest_candidate = manifest_path.parent / path
    if manifest_candidate.exists():
        return manifest_candidate
    return asset_candidate


def _as_bool(value: Any, default: bool = True) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _image_doc_type(raw_doc_type: str | None, path: Path, *, legacy: bool = False) -> str:
    if raw_doc_type in ("table", "graph"):
        return raw_doc_type
    if legacy:
        prefix = path.stem.split(".")[0]
        return LEGACY_IMAGE_DOC_TYPES.get(prefix, "table")
    return "table"


def _normalize_spec(
    raw: dict[str, Any],
    manifest_path: Path,
    assets_dir: Path,
    *,
    legacy: bool = False,
) -> SourceSpec:
    if not isinstance(raw, dict):
        raise ValueError(f"manifest 中的 sources 条目必须是对象：{raw!r}")

    source_id = str(raw.get("id") or "").strip()
    url = str(raw.get("url") or "").strip() or None
    path_raw = raw.get("path")
    kind = str(raw.get("kind") or "").strip().lower()

    if not kind and url:
        kind = "url"
    if not kind and path_raw:
        kind = kind_for_suffix(Path(str(path_raw)).suffix) or ""
    if not kind:
        raise ValueError(f"素材缺少 kind 且无法按后缀识别：{raw!r}")

    adapter = get_adapter(kind)
    path: Path | None = None
    if kind == "url":
        if not url:
            raise ValueError(f"URL 来源缺少 url 字段：{source_id or raw!r}")
        if not source_id:
            source_id = url
        if not url.startswith(("http://", "https://")):
            raise ValueError(f"URL 来源只支持 http/https：{url}")
    else:
        if not path_raw:
            raise ValueError(f"{kind} 来源缺少 path 字段：{source_id or raw!r}")
        path = _resolve_path(str(path_raw), manifest_path, assets_dir)
        if not source_id:
            source_id = path.name
        if not path.is_file():
            raise FileNotFoundError(f"素材文件不存在：{path}")

    raw_doc_type = raw.get("doc_type")
    doc_type = str(raw_doc_type).strip() if raw_doc_type else adapter.default_doc_type
    if kind == "image":
        doc_type = _image_doc_type(doc_type, path, legacy=legacy)  # type: ignore[arg-type]

    metadata = raw.get("metadata") or {}
    if not isinstance(metadata, dict):
        raise ValueError(f"素材 metadata 必须是对象：{source_id}")

    return SourceSpec(
        id=source_id,
        kind=kind,
        path=path,
        url=url,
        doc_type=doc_type,
        enabled=_as_bool(raw.get("enabled")),
        metadata=dict(metadata),
    )


def _from_manifest(
    manifest_path: Path,
    assets_dir: Path,
    *,
    legacy: bool = False,
) -> list[SourceSpec]:
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"读取 RAG manifest 失败：{manifest_path}（{exc}）") from exc

    raw_sources = data.get("sources", []) if isinstance(data, dict) else data
    if isinstance(raw_sources, dict):
        normalized = []
        for source_id, raw in raw_sources.items():
            item = dict(raw) if isinstance(raw, dict) else {}
            item.setdefault("id", source_id)
            normalized.append(item)
        raw_sources = normalized
    if not isinstance(raw_sources, list):
        raise ValueError(f"manifest.sources 必须是数组或对象：{manifest_path}")

    specs = [
        _normalize_spec(item, manifest_path, assets_dir, legacy=legacy)
        for item in raw_sources
    ]
    return [spec for spec in specs if spec.enabled]


def _discover(assets_dir: Path, *, legacy: bool = False) -> list[SourceSpec]:
    if not assets_dir.is_dir():
        return []
    paths = sorted((path for path in assets_dir.rglob("*") if path.is_file()), key=lambda p: str(p))
    name_counts = Counter(path.name for path in paths)
    specs: list[SourceSpec] = []
    for path in paths:
        kind = kind_for_suffix(path.suffix)
        if not kind:
            continue
        source_id = (
            path.name
            if name_counts[path.name] == 1
            else path.relative_to(assets_dir).as_posix()
        )
        doc_type = "text"
        if kind == "image":
            doc_type = _image_doc_type(None, path, legacy=legacy)
        specs.append(
            SourceSpec(
                id=source_id,
                kind=kind,
                path=path,
                doc_type=doc_type,
                metadata={"discovered": True},
            )
        )
    return specs


def load_specs(
    manifest_path: Path | str | None = None,
    assets_dir: Path | str | None = None,
    *,
    external_adapters: bool = True,
    profile: RagProfile | None = None,
) -> list[SourceSpec]:
    """加载启用中的素材声明；manifest 不存在时自动发现素材目录。"""
    p = profile or default_profile()
    if external_adapters:
        load_external(p.adapter_modules)

    manifest = Path(manifest_path).expanduser() if manifest_path else p.manifest_path
    assets = Path(assets_dir).expanduser() if assets_dir else p.assets_dir
    if not manifest.is_absolute():
        manifest = BACKEND_ROOT / manifest
    if not assets.is_absolute():
        assets = BACKEND_ROOT / assets

    legacy = p.rag_id == "genshin"
    specs = (
        _from_manifest(manifest, assets, legacy=legacy)
        if manifest.is_file()
        else _discover(assets, legacy=legacy)
    )
    seen: set[str] = set()
    for spec in specs:
        if spec.id in seen:
            raise ValueError(f"manifest 中存在重复素材 id：{spec.id}")
        seen.add(spec.id)
    return specs


__all__ = ["MANIFEST_VERSION", "load_specs"]
