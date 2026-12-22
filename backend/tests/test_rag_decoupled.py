"""RAG 解耦架构测试：manifest、适配器注册、全量/增量策略与在线接口闸门。"""

from __future__ import annotations

import hashlib
import json
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.routes import rag as rag_api
from app.rag import ingest, sources, updater, vectorstore
from app.rag.config import default_profile
from app.rag.contracts import DocumentPart, ParsedDocument, SourceSpec
from app.rag.manifest import load_specs
from app.rag.updater import (
    RagUpdateService,
    RebuildRequired,
    UpdateResult,
    load_state,
)
from tests.helpers import TempDirMixin


class FakeEmbeddings:
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[float(len(text))] for text in texts]


class MemoryAdapter:
    """不触碰缓存与外部服务的测试适配器。"""

    kind = "fake"
    suffixes = frozenset()
    default_doc_type = "text"
    refresh_required = False

    def fingerprint(self, spec: SourceSpec) -> str:
        return hashlib.sha256(spec.path.read_bytes()).hexdigest()  # type: ignore[union-attr]

    def parse(self, spec: SourceSpec, *, force: bool = False, profile=None) -> ParsedDocument:
        del force
        content = spec.path.read_text(encoding="utf-8")  # type: ignore[union-attr]
        return ParsedDocument(
            source_id=spec.id,
            kind=self.kind,
            doc_type="text",
            fingerprint=self.fingerprint(spec),
            parts=[DocumentPart(key="full", content=content, metadata={})],
        )


class ManifestTests(TempDirMixin, unittest.TestCase):
    def test_auto_discovery_routes_by_suffix(self):
        assets = self.make_temp_dir() / "assets"
        assets.mkdir()
        (assets / "note.txt").write_text("测试文本" * 10, encoding="utf-8")
        (assets / "3.png").write_bytes(b"fake-image")

        specs = load_specs(assets_dir=assets, external_adapters=False)
        by_id = {spec.id: spec for spec in specs}
        self.assertEqual(by_id["note.txt"].kind, "text")
        self.assertEqual(by_id["3.png"].kind, "image")
        self.assertEqual(by_id["3.png"].doc_type, "table")

    def test_manifest_declares_url_and_relative_path(self):
        root = self.make_temp_dir()
        assets = root / "assets"
        assets.mkdir()
        (assets / "lore.md").write_text("正文" * 20, encoding="utf-8")
        manifest = root / "manifest.json"
        manifest.write_text(
            json.dumps({
                "version": 1,
                "sources": [
                    {"id": "lore", "kind": "text", "path": "lore.md"},
                    {
                        "id": "web",
                        "kind": "url",
                        "url": "https://example.invalid/lore",
                        "doc_type": "web",
                    },
                    {"id": "disabled", "kind": "url", "url": "https://x.invalid", "enabled": False},
                ],
            }),
            encoding="utf-8",
        )

        specs = load_specs(manifest, assets, external_adapters=False)
        self.assertEqual([spec.id for spec in specs], ["lore", "web"])
        self.assertEqual(specs[0].path, assets / "lore.md")
        self.assertEqual(specs[1].url, "https://example.invalid/lore")

    def test_unknown_kind_is_rejected(self):
        root = self.make_temp_dir()
        manifest = root / "manifest.json"
        manifest.write_text(
            json.dumps({"sources": [{"id": "x", "kind": "unknown", "path": "x.bin"}]}),
            encoding="utf-8",
        )
        with self.assertRaises(ValueError):
            load_specs(manifest, root / "assets", external_adapters=False)


class AdapterRegistryTests(unittest.TestCase):
    def test_builtin_suffix_mapping(self):
        self.assertEqual(sources.kind_for_suffix(".pdf"), "pdf")
        self.assertEqual(sources.kind_for_suffix(".docx"), "docx")
        self.assertEqual(sources.kind_for_suffix(".pptx"), "pptx")
        self.assertEqual(sources.kind_for_suffix(".xlsx"), "xlsx")
        self.assertIsNone(sources.kind_for_suffix(".future"))

    def test_external_adapter_can_be_registered(self):
        original = sources.registered_adapters()
        self.addCleanup(self._restore_registry, original)
        sources.register(MemoryAdapter())
        self.assertEqual(sources.kind_for_suffix(".future"), None)
        self.assertIs(sources.get_adapter("fake").__class__, MemoryAdapter)
        with self.assertRaises(ValueError):
            sources.get_adapter("missing")

    @staticmethod
    def _restore_registry(original: dict) -> None:
        sources._REGISTRY.clear()
        sources._REGISTRY.update(original)


class UpdateStrategyTests(TempDirMixin, unittest.TestCase):
    def setUp(self):
        self.root = self.make_temp_dir()
        self.source_path = self.root / "a.txt"
        self.source_path.write_text("第一版正文" * 10, encoding="utf-8")
        self.specs = [
            SourceSpec(id="a.txt", kind="fake", path=self.source_path, doc_type="text")
        ]
        self.current_specs = list(self.specs)
        self.collections: dict[str, dict[str, dict]] = {}
        self.active = {"name": "genshin_lore"}
        self.reloads = 0

        original = sources.registered_adapters()
        self.addCleanup(self._restore_registry, original)
        sources.register(MemoryAdapter())

        self._patch("app.rag.updater.load_specs", side_effect=lambda *a, **k: list(self.current_specs))
        self._patch("app.rag.updater.get_embeddings", return_value=FakeEmbeddings())
        self._patch("app.rag.updater.upsert_chunks", side_effect=self._upsert)
        self._patch("app.rag.updater.delete_by_ids", side_effect=self._delete)
        self._patch("app.rag.updater.drop_collection", side_effect=self._drop)
        self._patch("app.rag.updater.ensure_collection", side_effect=self._ensure)
        self._patch("app.rag.updater.get_active_collection", side_effect=lambda profile=None: self.active["name"])
        self._patch("app.rag.updater.set_active_collection", side_effect=self._set_active)
        self._patch("app.rag.updater.reload_client", side_effect=self._reload)

    @staticmethod
    def _restore_registry(original: dict) -> None:
        sources._REGISTRY.clear()
        sources._REGISTRY.update(original)

    def _patch(self, target: str, **kwargs):
        patcher = mock.patch(target, **kwargs)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _collection(self, name: str) -> dict[str, dict]:
        return self.collections.setdefault(name, {})

    def _upsert(self, chunks, vectors, collection_name=None, profile=None) -> int:
        name = collection_name or self.active["name"]
        rows = self._collection(name)
        for chunk in chunks:
            rows[updater.make_chunk_id(chunk)] = chunk
        return len(chunks)

    def _delete(self, ids, collection_name=None, profile=None) -> int:
        name = collection_name or self.active["name"]
        rows = self._collection(name)
        for chunk_id in ids:
            rows.pop(chunk_id, None)
        return len(ids)

    def _drop(self, collection_name=None, profile=None) -> bool:
        name = collection_name or self.active["name"]
        existed = name in self.collections
        self.collections[name] = {}
        return existed

    def _ensure(self, client=None, collection_name=None, profile=None) -> None:
        self._collection(collection_name or self.active["name"])

    def _set_active(self, name: str, profile=None) -> str:
        self.active["name"] = name
        return name

    def _reload(self, profile=None) -> None:
        self.reloads += 1

    def _service(self) -> RagUpdateService:
        return RagUpdateService(
            state_path=self.root / "state.json",
            splitter_version=7,
        )

    def test_incremental_skips_unchanged_and_cleans_changed_source(self):
        service = self._service()
        first = service.update("incremental")
        self.assertEqual((first.added, first.written), (1, 1))

        second = service.update("incremental")
        self.assertEqual((second.unchanged, second.written, second.deleted), (1, 0, 0))

        self.source_path.write_text("第二版正文" * 12, encoding="utf-8")
        third = service.update("incremental")
        self.assertEqual((third.updated, third.written, third.deleted), (1, 1, 1))

        self.current_specs = []
        fourth = service.update("incremental")
        self.assertEqual((fourth.removed, fourth.deleted), (1, 1))
        self.assertEqual(self._collection("genshin_lore"), {})

    def test_dry_run_does_not_write_or_save_state(self):
        service = self._service()
        result = service.update("incremental", dry_run=True)
        self.assertEqual(result.added, 1)
        self.assertEqual((result.written, result.deleted), (0, 0))
        self.assertFalse((self.root / "state.json").exists())

    def test_full_builds_target_collection_and_switches_pointer(self):
        service = self._service()
        self._collection("genshin_lore")["old"] = {"id": "old"}
        result = service.update("full", target_collection="genshin_lore_v2")

        self.assertEqual(result.collection, "genshin_lore_v2")
        self.assertEqual(self.active["name"], "genshin_lore_v2")
        self.assertEqual(self.reloads, 1)
        self.assertEqual(len(self._collection("genshin_lore_v2")), 1)
        state = json.loads((self.root / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["splitter_version"], 7)
        self.assertEqual(list(state["sources"]), ["a.txt"])

    def test_version_mismatch_requires_full_rebuild(self):
        state_path = self.root / "state.json"
        state_path.write_text(
            json.dumps({"schema_version": 1, "embedding_model": "x", "sources": {}}),
            encoding="utf-8",
        )
        with self.assertRaises(RebuildRequired) as raised:
            load_state(state_path, 7)
        self.assertIn("--mode full", str(raised.exception))


class IngestCliTests(TempDirMixin, unittest.TestCase):
    def test_part_filter_does_not_open_non_pdf_sources(self):
        root = self.make_temp_dir()
        text_path = root / "lore.txt"
        text_path.write_text("文本素材" * 20, encoding="utf-8")
        spec = SourceSpec(id="lore.txt", kind="text", path=text_path, doc_type="text")
        service = RagUpdateService(state_path=root / "state.json")

        with mock.patch.object(updater, "load_specs", return_value=[spec]):
            selected, part_keys, restricted = ingest._selected_specs(service, "all", "all")

        self.assertEqual([item.id for item in selected], ["lore.txt"])
        self.assertEqual(part_keys, set())
        self.assertFalse(restricted)

    def test_main_reports_successful_result(self):
        root = self.make_temp_dir()
        text_path = root / "lore.txt"
        text_path.write_text("文本素材" * 20, encoding="utf-8")
        spec = SourceSpec(id="lore.txt", kind="text", path=text_path, doc_type="text")
        service = mock.Mock()
        service.specs.return_value = [spec]
        service.update.return_value = UpdateResult(
            mode="incremental", total=1, added=1, dry_run=True, collection="genshin_lore"
        )

        argv = ["ingest", "--dry-run", "--mode", "incremental"]
        with mock.patch.object(sys, "argv", argv), mock.patch.object(
            ingest, "setup_logging"
        ), mock.patch.object(ingest, "RagUpdateService", return_value=service):
            ingest.main()

        service.update.assert_called_once()
        self.assertEqual(service.update.call_args.args[0], "incremental")


class VectorstoreSwitchTests(TempDirMixin, unittest.TestCase):
    def test_active_collection_round_trip(self):
        from app.rag.config import RagProfile

        profile = default_profile()
        path = self.make_temp_dir() / "active.json"
        with mock.patch.object(
            RagProfile,
            "active_collection_path",
            new_callable=mock.PropertyMock,
            return_value=path,
        ):
            vectorstore.set_active_collection("genshin_lore_v3", profile)
            self.assertEqual(vectorstore.get_active_collection(profile), "genshin_lore_v3")
            vectorstore.set_active_collection("genshin_lore", profile)
            self.assertEqual(vectorstore.get_active_collection(profile), "genshin_lore")

    def test_reload_clears_client_cache_and_retrieval_cache(self):
        vectorstore._client_cache["sig"] = object()  # type: ignore[assignment]
        with mock.patch("app.rag.retriever.clear_cache") as clear_cache:
            vectorstore.reload_client()
        self.assertEqual(vectorstore._client_cache, {})
        clear_cache.assert_called_once_with(None)


class RagRouteTests(TempDirMixin, unittest.TestCase):
    def test_update_route_is_closed_by_default(self):
        app = FastAPI()
        app.include_router(rag_api.router, prefix="/api/v1")
        client = TestClient(app)
        with mock.patch.object(
            rag_api, "default_profile", return_value=default_profile()
        ):
            response = client.post("/api/v1/rag/update", json={"mode": "incremental"})
        self.assertEqual(response.status_code, 404)

    def test_admin_requires_whitelisted_account(self):
        from dataclasses import replace

        request = SimpleNamespace(
            state=SimpleNamespace(user_id="u1", account={"id": "u1"})
        )
        profile = replace(
            default_profile(),
            online_update_enabled=True,
            online_update_users=frozenset({"u2"}),
        )
        with mock.patch.object(rag_api, "_resolve_profile", return_value=profile):
            with self.assertRaises(HTTPException) as raised:
                rag_api.require_rag_admin_for("genshin", request)  # type: ignore[arg-type]
        self.assertEqual(raised.exception.status_code, 403)

    def test_update_route_delegates_to_shared_service(self):
        app = FastAPI()
        app.include_router(rag_api.router, prefix="/api/v1")
        app.dependency_overrides[rag_api.require_rag_admin] = lambda: "u1"
        client = TestClient(app)

        service = mock.Mock()
        service.update.return_value = UpdateResult(
            mode="incremental", total=1, added=1, collection="genshin_lore"
        )
        with mock.patch.object(
            rag_api, "build_update_service", return_value=service
        ):
            response = client.post(
                "/api/v1/rag/update",
                json={"mode": "incremental", "dry_run": True, "force": True, "only_ids": ["a.txt"]},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["added"], 1)
        service.update.assert_called_once()
        kwargs = service.update.call_args.kwargs
        self.assertTrue(kwargs["dry_run"])
        self.assertTrue(kwargs["force"])
        self.assertEqual(kwargs["only_ids"], {"a.txt"})


if __name__ == "__main__":
    unittest.main()
