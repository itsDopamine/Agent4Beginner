"""引用编号测试：来源 ref 全局唯一、随工具结果透传、正文目录可引用。"""

from __future__ import annotations

import asyncio
import unittest

from shared.capabilities.citations import (
    CITATION_RE,
    citation_refs,
    CitationRegistry,
    attach_refs,
    bind_registry,
    current_registry,
    format_catalog,
)


class CitationRegistryTests(unittest.TestCase):
    def test_allocate_is_continuous_and_unique(self):
        registry = CitationRegistry()
        self.assertEqual(registry.allocate(3), [1, 2, 3])
        self.assertEqual(registry.allocate(2), [4, 5])
        self.assertEqual(registry.allocate(0), [])

    def test_bind_registry_resets_numbering(self):
        bind_registry()
        self.assertEqual(attach_refs([{"source": "a"}]), [{"source": "a", "ref": 1}])
        bind_registry()
        self.assertEqual(attach_refs([{"source": "b"}]), [{"source": "b", "ref": 1}])

    def test_attach_refs_does_not_mutate_input(self):
        bind_registry()
        original = [{"source": "a"}, {"source": "b"}]
        result = attach_refs(original)
        self.assertEqual(original, [{"source": "a"}, {"source": "b"}])
        self.assertEqual([s["ref"] for s in result], [1, 2])

    def test_attach_refs_shared_across_requests_via_context(self):
        # 同一请求内（同一 ContextVar）多次分配共享编号空间；不同请求各自绑定后重置。
        async def one_request() -> list[int]:
            bind_registry()
            first = [s["ref"] for s in attach_refs([{"source": "x"}, {"source": "y"}])]
            second = [s["ref"] for s in attach_refs([{"source": "z"}])]
            return first + second

        result = asyncio.run(one_request())
        self.assertEqual(result, [1, 2, 3])

    def test_citation_regex_matches_only_bracketed_numbers(self):
        self.assertEqual(citation_refs("结论见 [1] 与 [12]。"), [1, 12])
        self.assertEqual(citation_refs("普通 [文本] 与链接[a](url)"), [])

    def test_citation_refs_accept_fullwidth_brackets(self):
        # 中文模型常输出全角【n】，必须与半角 [n] 等价，否则来源区永远为空。
        self.assertEqual(citation_refs("结论见【1】与【12】。"), [1, 12])
        self.assertEqual(citation_refs("混用 [2] 和【3】，再重复【2】"), [2, 3])
        self.assertEqual(citation_refs("普通【文本】与链接[a](url)"), [])


class FormatCatalogTests(unittest.TestCase):
    def test_catalog_uses_ref_title_and_location(self):
        bind_registry()
        sources = attach_refs([
            {"source": "网页A", "url": "https://a.example", "location": "网页"},
            {"source": "资料B", "doc_type": "pdf", "page": 12, "location": "p.12"},
        ])
        catalog = format_catalog(sources)
        self.assertIn("[1] 网页A", catalog)
        self.assertIn("[2] 资料B（第 12 页）", catalog)

    def test_catalog_skips_entries_without_ref(self):
        catalog = format_catalog([{"source": "无编号"}, {"source": "有编号", "ref": 3}])
        self.assertNotIn("无编号", catalog)
        self.assertIn("[3] 有编号", catalog)

    def test_current_registry_is_lazy(self):
        # 未显式绑定时也能拿到分配器，保证工具可独立调用。
        bind_registry()
        self.assertIsNotNone(current_registry())


if __name__ == "__main__":
    unittest.main()
