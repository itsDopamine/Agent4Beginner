"""提示词分层能力：通用基础条款 + 领域段落。

这是"基础能力是抽象"的落点之一：BASE_PROMPT 只定义与领域无关的通则，
具体模式通过 domain_prompt 覆盖/追加自己的身份与流程。基础条款会随业务演进，
变更时须同步 idoc/Agent能力分层设计.md。
"""

from __future__ import annotations

BASE_PROMPT = """你是一名可靠、专业的 AI 助手。请遵守以下通用准则：
1. 先给结论，再给依据；回答要有条理，不照抄资料原文，必要时总结概括。
2. 只使用工具或资料中真实出现的信息；无法确认时明确说明，不要编造事实。
3. 按任务需要使用可用工具，一次检索足够时不要重复调用；引用要标明真实来源。
4. 与任务无关的寒暄、致谢或操作类问题直接回答，不需要调用工具。"""


def build_system_prompt(domain_prompt: str = "") -> str:
    """把通用基础条款与领域段落拼成最终 system_prompt。"""
    domain_prompt = (domain_prompt or "").strip()
    if not domain_prompt:
        return BASE_PROMPT
    return f"{BASE_PROMPT}\n\n{domain_prompt}"


__all__ = ["BASE_PROMPT", "build_system_prompt"]
