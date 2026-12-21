"""文本归一工具测试：搜索摘要清洗需容忍畸形 Markdown 图片/链接语法。"""

from __future__ import annotations

import unittest

from app.core.text import clean_snippet


class CleanSnippetTests(unittest.TestCase):
    def test_standard_markdown_image_is_removed(self):
        text = "摘要 ![封面](https://img.example.com/a.png) 继续"
        self.assertEqual(clean_snippet(text), "摘要 继续")

    def test_markdown_link_keeps_label(self):
        text = "见 [原文](https://example.com/a) 了解详情"
        self.assertEqual(clean_snippet(text), "见 原文 了解详情")

    def test_malformed_image_fragments_are_stripped(self):
        # 用户截图中出现的截断/畸形语法：语法碎片删掉，但正文要保留
        cases = [
            ("!(!一天零一页![ 分享者推荐 追番", "分享者推荐 追番"),
            ("![(w=750&h=500) 分享者推荐！追番 因次元：动漫共和国:", "分享者推荐！追番"),
            ("标题 ![封面(https://x.png 正文继续", "正文继续"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                cleaned = clean_snippet(raw)
                self.assertNotIn("![", cleaned)
                self.assertNotIn("](", cleaned)
                self.assertNotIn("https://", cleaned)
                self.assertIn(expected, cleaned)

    def test_bare_url_and_noise_are_removed(self):
        text = "访问 https://example.com/a?b=1 获取 详情"
        self.assertEqual(clean_snippet(text), "访问 获取 详情")

    def test_plain_text_is_preserved(self):
        text = "提瓦特由七个国家组成，其中至冬由女皇统治。"
        self.assertEqual(clean_snippet(text), text)

    def test_non_string_input_is_safe(self):
        self.assertEqual(clean_snippet(None), "")
        self.assertEqual(clean_snippet(123), "123")


if __name__ == "__main__":
    unittest.main()
