"""模型列表缓存、刷新绕过、失败回退与能力过滤测试。"""

from __future__ import annotations

import asyncio
import unittest
from unittest import mock

import genshin.api.v1.models as models
from shared.cache import TTLCache


class FakeClock:
    def __init__(self, start: float = 100.0):
        self.now = start

    def __call__(self) -> float:
        return self.now


class FetchAndFilterTests(unittest.TestCase):
    def _quota(self, model, remaining, type_="Text"):
        return {
            "model": model,
            "type": type_,
            "remaining": remaining,
            "total": remaining * 2,
            "remaining_percent": 50.0,
            "usage_percent": 50.0,
            "expires_at": 123,
        }

    def test_fetch_filters_excluded_models_and_limits_to_five(self):
        quotas = [
            self._quota("qwen-mt-flash", 900),
            self._quota("decision-model", 800),
            self._quota("qwen4-max", 500),
            self._quota("qwen3.5-omni-plus", 400),
            self._quota("deepseek-v4.1-flash", 300),
            self._quota("other-model", 200),
            self._quota("extra-model", 100),
            self._quota("zero-model", 0),
            self._quota("audio-model", 999, type_="Audio"),
        ]

        class FakeClient:
            def list_free_tier_quotas(self):
                return quotas

        with mock.patch.object(models, "BailianClient", FakeClient), mock.patch.object(
            models,
            "MODELS_EXCLUDE",
            {"qwen-mt-flash", "decision-model"},
        ), mock.patch.object(models, "RESULT_LIMIT", 5):
            items = models._fetch_models_sync()
        names = [item["model"] for item in items]
        self.assertEqual(
            names,
            [
                "qwen4-max",
                "qwen3.5-omni-plus",
                "deepseek-v4.1-flash",
                "other-model",
                "extra-model",
            ],
        )
        self.assertNotIn("qwen-mt-flash", names)
        self.assertNotIn("decision-model", names)
        self.assertNotIn("zero-model", names)
        self.assertNotIn("audio-model", names)
        self.assertEqual(items[0]["remaining"], 500)
        self.assertEqual(items[0]["remaining_percent"], 50.0)

    def test_fetch_respects_empty_exclude(self):
        quotas = [self._quota(f"m{i}", 100 - i) for i in range(6)]

        class FakeClient:
            def list_free_tier_quotas(self):
                return quotas

        with mock.patch.object(models, "BailianClient", FakeClient), mock.patch.object(
            models, "MODELS_EXCLUDE", set()
        ), mock.patch.object(models, "RESULT_LIMIT", 5):
            items = models._fetch_models_sync()
        self.assertEqual(len(items), 5)


class ModelsEndpointCacheTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.cache = TTLCache(maxsize=1, ttl=60, clock=self.clock)
        self.fetch_calls: list[int] = []
        self.fail = [False]

        def fake_fetch():
            self.fetch_calls.append(1)
            if self.fail[0]:
                raise RuntimeError("quota api down")
            return [
                {
                    "model": f"model-{len(self.fetch_calls)}",
                    "type": "Text",
                    "remaining": 100.0,
                    "total": 200.0,
                    "remaining_percent": 50.0,
                    "usage_percent": 50.0,
                    "expires_at": None,
                }
            ]

        patchers = [
            mock.patch.object(models, "_models_cache", self.cache),
            mock.patch.object(models, "_last_good_models", None),
            mock.patch.object(models, "_fetch_models_sync", fake_fetch),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_cache_hit_refresh_and_ttl_expiry(self):
        first = asyncio.run(models.list_available_models())
        second = asyncio.run(models.list_available_models(refresh=False))
        self.assertEqual(first[0].model, "model-1")
        self.assertEqual(second[0].model, "model-1")
        self.assertEqual(len(self.fetch_calls), 1)

        refreshed = asyncio.run(models.list_available_models(refresh=True))
        self.assertEqual(refreshed[0].model, "model-2")
        self.assertEqual(len(self.fetch_calls), 2)

        self.clock.now += 61
        expired = asyncio.run(models.list_available_models())
        self.assertEqual(expired[0].model, "model-3")
        self.assertEqual(len(self.fetch_calls), 3)

    def test_failure_returns_last_good_then_empty(self):
        first = asyncio.run(models.list_available_models())
        self.assertEqual(first[0].model, "model-1")
        self.fail[0] = True
        fallback = asyncio.run(models.list_available_models(refresh=True))
        self.assertEqual(fallback[0].model, "model-1")

        models._last_good_models = None
        empty = asyncio.run(models.list_available_models(refresh=True))
        self.assertEqual(empty, [])

    def test_cache_disabled_still_fetches(self):
        with mock.patch.object(models, "_models_cache", None):
            first = asyncio.run(models.list_available_models())
            second = asyncio.run(models.list_available_models())
        self.assertEqual(first[0].model, "model-1")
        self.assertEqual(second[0].model, "model-2")
        self.assertEqual(len(self.fetch_calls), 2)


if __name__ == "__main__":
    unittest.main()
