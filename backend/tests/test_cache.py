"""TTL+LRU 缓存、检索缓存与来源结构化输出测试。"""

from __future__ import annotations

import unittest
from unittest import mock

from app.agent.citations import bind_registry
from app.core.cache import TTLCache


class FakeClock:
    def __init__(self, start: float = 1000.0):
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class TTLCacheTests(unittest.TestCase):
    def test_hit_miss_stats_and_expiry(self):
        clock = FakeClock()
        cache = TTLCache(maxsize=4, ttl=10, clock=clock)
        self.assertTrue(cache.enabled)
        self.assertIsNone(cache.get("a"))
        cache.set("a", 1)
        self.assertEqual(cache.get("a"), 1)
        stats = cache.stats()
        self.assertEqual(stats["entries"], 1)
        self.assertEqual(stats["hits"], 1)
        self.assertEqual(stats["misses"], 1)
        self.assertEqual(stats["hit_rate"], 0.5)
        self.assertEqual(stats["maxsize"], 4)
        self.assertEqual(stats["ttl"], 10)
        clock.advance(11)
        self.assertIsNone(cache.get("a"))
        self.assertEqual(cache.stats()["entries"], 0)

    def test_lru_eviction(self):
        clock = FakeClock()
        cache = TTLCache(maxsize=2, ttl=10, clock=clock)
        cache.set("a", 1)
        cache.set("b", 2)
        self.assertEqual(cache.get("a"), 1)  # a 最近使用
        cache.set("c", 3)  # 淘汰最久未用的 b
        self.assertIsNone(cache.get("b"))
        self.assertEqual(cache.get("a"), 1)
        self.assertEqual(cache.get("c"), 3)
        stats = cache.stats()
        self.assertEqual(stats["entries"], 2)
        self.assertEqual(stats["evictions"], 1)

    def test_set_existing_key_refreshes_without_eviction(self):
        cache = TTLCache(maxsize=1, ttl=10, clock=FakeClock())
        cache.set("a", 1)
        cache.set("a", 2)
        self.assertEqual(cache.get("a"), 2)
        self.assertEqual(cache.stats()["evictions"], 0)

    def test_delete_clear_and_disabled(self):
        clock = FakeClock()
        cache = TTLCache(maxsize=2, ttl=5, clock=clock)
        cache.set("a", 1)
        self.assertTrue(cache.delete("a"))
        self.assertFalse(cache.delete("a"))
        cache.set("b", 2)
        cache.clear(reset_stats=True)
        self.assertEqual(cache.stats()["entries"], 0)
        self.assertEqual(cache.get("b"), None)

        disabled = TTLCache(maxsize=0, ttl=5)
        self.assertFalse(disabled.enabled)
        disabled.set("a", 1)
        self.assertIsNone(disabled.get("a"))

        expired_by_ttl = TTLCache(maxsize=2, ttl=0)
        self.assertFalse(expired_by_ttl.enabled)
        expired_by_ttl.set("a", 1)
        self.assertIsNone(expired_by_ttl.get("a"))

    def test_stats_prunes_expired_entries(self):
        clock = FakeClock()
        cache = TTLCache(maxsize=2, ttl=5, clock=clock)
        cache.set("a", 1)
        clock.advance(3)
        cache.set("b", 2)
        clock.advance(3)  # a 过期，b 未过期
        stats = cache.stats()
        self.assertEqual(stats["entries"], 1)
        self.assertEqual(cache.get("b"), 2)


class _Emb:
    def __init__(self, counter: dict):
        self.counter = counter

    def embed_query(self, text: str):
        self.counter["embed"] += 1
        return [0.1, 0.2]


class RetrievalCacheTests(unittest.TestCase):
    def setUp(self):
        from dataclasses import replace

        import app.rag.retriever as rt
        from app.rag.config import default_profile

        self.rt = rt
        self.clock = FakeClock()
        self.counter = {"embed": 0, "search": 0, "rerank": 0}
        self.search_error: list[Exception | None] = [None]
        self.rerank_result: list = ["ordered"]  # None 表示重排降级
        self.search_hits: list[dict] = [
            {"content": "第一条内容", "source": "a.pdf", "doc_type": "pdf", "page": 1},
            {"content": "第二条内容", "source": "b.pdf", "doc_type": "pdf", "page": 2},
        ]
        self.version = {"value": "v1"}
        profile = replace(
            default_profile(),
            retrieval_cache_enabled=True,
            rerank_enabled=True,
            hybrid_enabled=True,
        )

        self.patches = [
            mock.patch.object(
                rt,
                "_retrieval_caches",
                {profile.rag_id: TTLCache(maxsize=2, ttl=60, clock=self.clock)},
            ),
            mock.patch.object(rt, "default_profile", lambda: profile),
            mock.patch.object(
                rt, "_index_version", lambda *args, **kwargs: self.version["value"]
            ),
            mock.patch.object(rt, "get_embeddings", lambda *args, **kwargs: _Emb(self.counter)),
        ]

        def fake_search(
            query_vector, query_text=None, limit=0, candidates=0, hybrid=True, **kwargs
        ):
            self.counter["search"] += 1
            if self.search_error[0] is not None:
                raise self.search_error[0]
            return [dict(hit) for hit in self.search_hits]

        def fake_rerank(query, hits, top_k, **kwargs):
            self.counter["rerank"] += 1
            result = self.rerank_result[0]
            if result is None:
                return None
            if result == "ordered":
                return list(reversed(hits))[:top_k]
            return result

        self.patches.append(mock.patch.object(rt, "search", fake_search))
        self.patches.append(mock.patch.object(rt, "rerank", fake_rerank))
        for patch in self.patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_hit_reuses_result_and_normalizes_query(self):
        first = self.rt.get_hits("  提瓦特  历史 ", top_k=2)
        second = self.rt.get_hits("提瓦特 历史", top_k=2)
        self.assertEqual(len(first), 2)
        self.assertEqual(self.counter["embed"], 1)
        self.assertEqual(self.counter["search"], 1)
        self.assertEqual(self.counter["rerank"], 1)
        self.assertEqual(second[0]["content"], "第二条内容")
        stats = self.rt.get_cache_stats()
        self.assertTrue(stats["enabled"])
        self.assertEqual(stats["hits"], 1)
        self.assertEqual(stats["entries"], 1)

    def test_cache_key_separates_mode_topk_and_index_version(self):
        self.rt.get_hits("同一问题", top_k=2)
        self.rt.get_hits("同一问题", top_k=3)
        self.rt.get_hits("同一问题", top_k=2, hybrid=False)
        self.rt.get_hits("同一问题", top_k=2, use_rerank=False)
        self.assertEqual(self.counter["embed"], 4)
        self.assertEqual(self.counter["search"], 4)
        self.version["value"] = "v2"
        self.rt.get_hits("同一问题", top_k=2)
        self.assertEqual(self.counter["embed"], 5)

    def test_rerank_degrade_not_cached_but_empty_hits_cached(self):
        self.rerank_result[0] = None
        self.rt.get_hits("降级问题", top_k=2)
        self.assertEqual(self.counter["embed"], 1)
        self.rt.get_hits("降级问题", top_k=2)
        self.assertEqual(self.counter["embed"], 2)
        self.assertEqual(self.rt.get_cache_stats()["entries"], 0)

        self.search_hits = []
        self.rerank_result[0] = []
        self.rt.get_hits("不存在问题", top_k=2)
        self.assertEqual(self.counter["embed"], 3)
        self.assertEqual(self.rt.get_hits("不存在问题", top_k=2), [])
        self.assertEqual(self.counter["embed"], 3)

    def test_errors_not_cached(self):
        self.search_error[0] = RuntimeError("milvus down")
        with self.assertRaises(RuntimeError):
            self.rt.get_hits("异常问题", top_k=2)
        self.search_error[0] = None
        hits = self.rt.get_hits("异常问题", top_k=2)
        self.assertEqual(len(hits), 2)
        self.assertEqual(self.counter["embed"], 2)

    def test_cached_value_is_deep_copied(self):
        hits = self.rt.get_hits("拷贝问题", top_k=2)
        hits[0]["content"] = "被调用方改坏"
        hits.append({"content": "多出来的"})
        again = self.rt.get_hits("拷贝问题", top_k=2)
        self.assertEqual(again[0]["content"], "第二条内容")
        self.assertEqual(len(again), 2)

    def test_use_cache_false_bypasses_cache(self):
        self.rt.get_hits("评估问题", top_k=2)
        before = self.rt.get_cache_stats()
        self.rt.get_hits("评估问题", top_k=2, use_cache=False)
        self.assertEqual(self.counter["embed"], 2)
        after = self.rt.get_cache_stats()
        self.assertEqual(after["entries"], before["entries"])
        self.assertEqual(after["hits"], before["hits"])

    def test_evaluate_case_disables_cache(self):
        import app.domains.genshin.rag.evaluate as evaluate

        recorded: list[dict] = []

        def fake_get_hits(query, top_k=0, **kwargs):
            recorded.append({"query": query, "top_k": top_k, **kwargs})
            return []

        with mock.patch.object(evaluate, "get_hits", fake_get_hits):
            hit, rr, rank = evaluate.evaluate_case(
                {"query": "测试", "keywords": ["x"]}, 6, hybrid=True
            )
        self.assertEqual((hit, rr, rank), (False, 0.0, None))
        self.assertIs(recorded[0]["use_cache"], False)
        self.assertEqual(recorded[0]["top_k"], 6)

    def test_clear_cache(self):
        self.rt.get_hits("清理问题", top_k=2)
        self.assertEqual(self.rt.get_cache_stats()["entries"], 1)
        self.rt.clear_cache()
        self.assertEqual(self.rt.get_cache_stats()["entries"], 0)


class RetrieveContextTests(unittest.TestCase):
    def setUp(self):
        import app.rag.retriever as rt

        self.rt = rt
        self.patch = mock.patch.object(rt, "get_hits")
        self.fake_get_hits = self.patch.start()
        self.addCleanup(self.patch.stop)
        # 运行时由 invoke 每次请求绑定；单测里显式绑定，保证 ref 从 1 开始
        bind_registry()

    def test_sources_include_snippet_and_dedupe(self):
        long_text = "很长的内容 " * 60
        self.fake_get_hits.return_value = [
            {"content": "正文一", "source": "a.pdf", "doc_type": "pdf", "page": 12, "chunk_index": 3},
            {"content": "正文一", "source": "a.pdf", "doc_type": "pdf", "page": 12, "chunk_index": 3},
            {"content": long_text, "source": "时间线.png", "doc_type": "table"},
            {"content": "正文三", "source": "a.pdf", "doc_type": "pdf", "page": 12, "chunk_index": 4},
        ]
        text, sources = self.rt.retrieve_context("问题")
        self.assertIn("[1] 来源：a.pdf（p.12）", text)
        self.assertIn("正文三", text)
        self.assertEqual(len(sources), 3)
        # 正文 [n] 与来源 ref 一一对应（去重后同文档不同片段各自独立编号）
        self.assertEqual([s["ref"] for s in sources], [1, 2, 3])
        for source in sources:
            self.assertIn(f"[{source['ref']}] 来源：{source['source']}", text)
        first = sources[0]
        self.assertEqual(first["source"], "a.pdf")
        self.assertEqual(first["location"], "p.12")
        self.assertEqual(first["doc_type"], "pdf")
        self.assertEqual(first["page"], 12)
        self.assertEqual(first["chunk_index"], 3)
        self.assertEqual(first["snippet"], "正文一")
        second = sources[1]
        self.assertEqual(second["location"], "表格图")
        self.assertNotIn("page", second)
        self.assertNotIn("chunk_index", second)
        self.assertLessEqual(len(second["snippet"]), 160)
        self.assertNotIn("  ", second["snippet"])

    def test_sources_limited_to_eight(self):
        self.fake_get_hits.return_value = [
            {"content": f"内容{i}", "source": f"f{i}.pdf", "doc_type": "pdf", "page": i + 1}
            for i in range(10)
        ]
        _, sources = self.rt.retrieve_context("很多结果")
        self.assertEqual(len(sources), 8)

    def test_unavailable_and_empty(self):
        self.fake_get_hits.side_effect = RuntimeError("down")
        text, sources = self.rt.retrieve_context("问题")
        self.assertTrue(text.startswith("知识库暂不可用"))
        self.assertEqual(sources, [])
        self.fake_get_hits.side_effect = None
        self.fake_get_hits.return_value = []
        text, sources = self.rt.retrieve_context("问题")
        self.assertEqual(text, "知识库中没有相关内容。")
        self.assertEqual(sources, [])
        self.assertEqual(self.rt.retrieve("问题"), text)


if __name__ == "__main__":
    unittest.main()
