"""RAG 基础能力多实例测试：profile 声明、实例隔离、工具工厂与按 rag_id 路由。"""

from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest import mock

from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from app.api.routes import rag as rag_api
from app.rag import config as rag_config
from app.rag import retriever, tool_factory, vectorstore
from app.rag.config import RagProfile, default_profile, register_profile
from app.rag.updater import UpdateResult
from tests.helpers import TempDirMixin


class _Emb:
    def __init__(self, counter: dict):
        self.counter = counter

    def embed_query(self, text: str):
        self.counter["embed"] += 1
        return [0.1, 0.2]


class RagProfileEnvTests(TempDirMixin, unittest.TestCase):
    def test_genshin_legacy_env_maps_without_migration(self):
        root = self.make_temp_dir()
        with mock.patch.dict(
            os.environ,
            {
                "GENSHIN_DB_DIR": str(root / "genshin_lore"),
                "GENSHIN_ASSETS_DIR": str(root / "assets"),
                "GENSHIN_COLLECTION": "genshin_lore",
                "GENSHIN_RAG_STATE": str(root / "genshin_lore" / "custom_state.json"),
                "GENSHIN_RAG_ONLINE_UPDATE": "1",
                "GENSHIN_RAG_UPDATE_USERS": "u1,u2",
                "GENSHIN_RAG_ADAPTER_MODULES": "my_adapters",
                "GENSHIN_VISION_MODEL": "qwen3.5-omni-plus",
                "GENSHIN_RAG_SCHEMA_VERSION": "3",
            },
            clear=False,
        ):
            profile = RagProfile.from_env("genshin", legacy_namespace="GENSHIN")
        self.assertEqual(profile.rag_id, "genshin")
        self.assertEqual(profile.db_dir, root / "genshin_lore")
        self.assertEqual(profile.assets_dir, root / "assets")
        self.assertEqual(profile.state_path, root / "genshin_lore" / "custom_state.json")
        self.assertEqual(profile.collection, "genshin_lore")
        self.assertEqual(profile.active_collection_path, root / "genshin_lore" / "active_collection.json")
        self.assertTrue(profile.online_update_enabled)
        self.assertEqual(profile.online_update_users, frozenset({"u1", "u2"}))
        self.assertEqual(profile.adapter_modules, ("my_adapters",))
        self.assertEqual(profile.vision_model, "qwen3.5-omni-plus")
        self.assertEqual(profile.schema_version, 3)

    def test_generic_profile_env_and_registry(self):
        root = self.make_temp_dir()
        original = dict(rag_config._PROFILES)

        def restore_profiles():
            rag_config._PROFILES.clear()
            rag_config._PROFILES.update(original)

        self.addCleanup(restore_profiles)
        original_tempdir = tempfile.tempdir
        self.addCleanup(setattr, tempfile, "tempdir", original_tempdir)

        with mock.patch.dict(
            os.environ,
            {
                "RAG_PROFILES": "genshin,recipe",
                "RAG_RECIPE_DB_DIR": str(root / "recipe_lore"),
                "RAG_RECIPE_ASSETS_DIR": str(root / "recipe_assets"),
                "RAG_RECIPE_COLLECTION": "recipe_kb",
                "RAG_RECIPE_ONLINE_UPDATE": "1",
                "RAG_RECIPE_UPDATE_USERS": "chef",
            },
            clear=False,
        ):
            rag_config.load_profiles_from_env()

        ids = rag_config.registered_profile_ids()
        self.assertIn("genshin", ids)
        self.assertIn("recipe", ids)
        recipe = rag_config.get_profile("recipe")
        self.assertEqual(recipe.db_dir, root / "recipe_lore")
        self.assertEqual(recipe.collection, "recipe_kb")
        self.assertEqual(recipe.online_update_users, frozenset({"chef"}))
        self.assertTrue(recipe.online_update_enabled)
        with self.assertRaises(KeyError):
            rag_config.get_profile("missing")

    def test_invalid_rag_id_rejected(self):
        with self.assertRaises(ValueError):
            RagProfile.from_env("../escape")


class ProfileIsolationTests(TempDirMixin, unittest.TestCase):
    def setUp(self):
        self.root = self.make_temp_dir()
        self.p1 = replace(
            default_profile(),
            rag_id="genshin",
            db_dir=self.root / "p1",
            state_path=self.root / "p1" / "state.json",
            schema_version=2,
        )
        self.p2 = replace(
            default_profile(),
            rag_id="recipe",
            collection="recipe_lore",
            db_dir=self.root / "p2",
            state_path=self.root / "p2" / "state.json",
            schema_version=3,
        )
        retriever.clear_cache()

    def tearDown(self):
        retriever.clear_cache()

    def test_active_collection_isolated_per_profile(self):
        vectorstore.set_active_collection("genshin_lore_v2", self.p1)
        self.assertEqual(vectorstore.get_active_collection(self.p1), "genshin_lore_v2")
        self.assertEqual(vectorstore.get_active_collection(self.p2), "recipe_lore")

    def test_retrieval_cache_isolated_per_profile(self):
        counter = {"embed": 0}
        patches = [
            mock.patch.object(retriever, "get_embeddings", lambda *a, **k: _Emb(counter)),
            mock.patch.object(retriever, "search", lambda *a, **k: [{"content": "资料"}]),
            mock.patch.object(retriever, "rerank", lambda query, hits, top_k, **k: list(hits)),
            mock.patch.object(retriever, "_index_version", lambda p: p.rag_id),
            mock.patch.object(retriever, "get_active_collection", lambda p: p.collection),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

        retriever.get_hits("同一问题", profile=self.p1)
        retriever.get_hits("同一问题", profile=self.p2)
        self.assertEqual(counter["embed"], 2)
        self.assertEqual(retriever.get_cache_stats(self.p1)["entries"], 1)
        self.assertEqual(retriever.get_cache_stats(self.p2)["entries"], 1)

        retriever.clear_cache(self.p1)
        self.assertEqual(retriever.get_cache_stats(self.p1)["entries"], 0)
        self.assertEqual(retriever.get_cache_stats(self.p2)["entries"], 1)

    def test_index_version_changes_with_schema(self):
        self.assertNotEqual(retriever._index_version(self.p1), retriever._index_version(self.p2))


class ToolFactoryTests(unittest.TestCase):
    def test_build_retrieve_tool_binds_profile_and_name(self):
        profile = replace(default_profile(), rag_id="recipe")
        with mock.patch.object(
            tool_factory,
            "retrieve_context",
            return_value=("资料正文", [{"source": "recipe.txt", "ref": 1}]),
        ) as retrieve_context:
            tool = tool_factory.build_retrieve_tool(
                "recipe", "retrieve_recipe", "检索菜谱知识库", profile=profile
            )
            content, artifact = asyncio.run(tool.coroutine("红烧肉"))

        self.assertEqual(tool.name, "retrieve_recipe")
        self.assertEqual(tool.description, "检索菜谱知识库")
        self.assertEqual(content, "资料正文")
        self.assertEqual(artifact["rag_id"], "recipe")
        self.assertEqual(artifact["status"], "done")
        self.assertEqual(artifact["sources"][0]["source"], "recipe.txt")
        self.assertEqual(retrieve_context.call_args.kwargs["profile"], profile)

    def test_genshin_tool_name_unchanged(self):
        from app.domains.genshin.rag.tool import retrieve_lore

        self.assertEqual(retrieve_lore.name, "retrieve_lore")

    def test_unknown_rag_id_rejected(self):
        with self.assertRaises(KeyError):
            tool_factory.build_retrieve_tool("unknown", "retrieve_unknown", "desc")


class ParameterizedRagRouteTests(TempDirMixin, unittest.TestCase):
    def setUp(self):
        self.root = self.make_temp_dir()
        self.genshin = replace(
            default_profile(),
            rag_id="genshin",
            db_dir=self.root / "genshin",
            online_update_enabled=False,
        )
        self.recipe = replace(
            default_profile(),
            rag_id="recipe",
            db_dir=self.root / "recipe",
            online_update_enabled=True,
            online_update_users=frozenset({"u1"}),
        )
        original = dict(rag_config._PROFILES)

        def restore_profiles():
            rag_config._PROFILES.clear()
            rag_config._PROFILES.update(original)

        self.addCleanup(restore_profiles)
        register_profile(self.genshin)
        register_profile(self.recipe)

        self.app = FastAPI()
        self.app.include_router(rag_api.router, prefix="/api/v1")
        self.client = TestClient(self.app)

    def test_status_by_rag_id(self):
        with mock.patch.object(rag_api, "get_status", side_effect=lambda p: {"rag_id": p.rag_id}):
            self.assertEqual(self.client.get("/api/v1/rag/genshin/status").json()["rag_id"], "genshin")
            self.assertEqual(self.client.get("/api/v1/rag/recipe/status").json()["rag_id"], "recipe")
            self.assertEqual(self.client.get("/api/v1/rag/status").json()["rag_id"], "genshin")

    def test_unknown_rag_id_returns_404(self):
        self.assertEqual(self.client.get("/api/v1/rag/unknown/status").status_code, 404)

    def test_admin_gate_uses_profile_whitelist(self):
        request = SimpleNamespace(state=SimpleNamespace(user_id="u1", account={"id": "u1"}))
        self.assertEqual(rag_api.require_rag_admin_for("recipe", request), "u1")  # type: ignore[arg-type]
        with self.assertRaises(HTTPException) as raised:
            rag_api.require_rag_admin_for("genshin", request)  # type: ignore[arg-type]
        self.assertEqual(raised.exception.status_code, 404)

    def test_update_by_rag_id_uses_matching_service(self):
        def _override(rag_id: str, request: Request) -> str:
            del rag_id, request
            return "u1"

        self.app.dependency_overrides[rag_api.require_rag_admin_for] = _override
        service = mock.Mock()
        service.update.return_value = UpdateResult(
            mode="incremental", total=1, added=1, collection="recipe_kb", rag_id="recipe"
        )
        with mock.patch.object(rag_api, "build_update_service", return_value=service) as factory:
            response = self.client.post(
                "/api/v1/rag/recipe/update", json={"mode": "incremental", "dry_run": True}
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["rag_id"], "recipe")
        factory.assert_called_once_with("recipe")


if __name__ == "__main__":
    unittest.main()
