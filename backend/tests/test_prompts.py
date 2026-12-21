"""提示词外置测试：按 mode key 从 prompts/*.md 加载，缺失时安全兜底。"""

from __future__ import annotations

import unittest
from unittest import mock

from shared.capabilities import prompts


class PromptFileTests(unittest.TestCase):
    def setUp(self):
        prompts.reload_prompts()

    def test_each_mode_has_a_prompt_file(self):
        for key in ("base", "general", "chef", "genshin"):
            with self.subTest(key=key):
                path = prompts.PROMPTS_DIR / f"{key}.md"
                self.assertTrue(path.is_file(), f"缺少提示词文件: {path}")
                self.assertTrue(prompts.domain_prompt(key).strip())

    def test_domain_prompt_matches_file_content(self):
        self.assertIn("私人厨师", prompts.domain_prompt("chef"))
        self.assertIn("提瓦特", prompts.domain_prompt("genshin"))
        self.assertIn("web_search", prompts.domain_prompt("general"))

    def test_build_system_prompt_composes_base_and_domain(self):
        text = prompts.build_system_prompt(key="genshin")
        self.assertIn("AI 助手", text)
        self.assertIn("提瓦特", text)
        self.assertIn("retrieve_lore", text)

    def test_build_system_prompt_legacy_domain_arg(self):
        # 兼容旧用法：直接传文本作为领域段
        text = prompts.build_system_prompt("自定义领域段")
        self.assertTrue(text.endswith("自定义领域段"))

    def test_base_prompt_requires_thinking_to_list_every_tool(self):
        # 思考与工具调用一一对应：多工具必须逐一列出，避免只提一个却发起多个调用。
        base = prompts.base_prompt()
        self.assertIn("逐一列出", base)
        self.assertIn("一一对应", base)

    def test_missing_key_returns_empty_domain(self):
        self.assertEqual(prompts.domain_prompt("no_such_mode"), "")

    def test_missing_base_file_falls_back(self):
        # 文件缺失时 base 回退到内置兜底，不抛异常；兜底仍含引用规则
        with mock.patch.object(prompts, "_read", side_effect=lambda name: ""):
            base = prompts.base_prompt()
        self.assertIn("AI 助手", base)
        self.assertIn("[编号]", base)
        self.assertIn("逐一列出", base)

    def test_reader_is_cached(self):
        prompts._read("base")
        first = prompts._read.cache_info().hits
        prompts._read("base")
        self.assertGreater(prompts._read.cache_info().hits, first)


if __name__ == "__main__":
    unittest.main()
