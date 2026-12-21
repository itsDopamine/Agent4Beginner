"""提示词分层能力：通用基础条款 + 模式领域段落，均从 prompts/ 下的 .md 文件加载。

- base.md 是所有模式共享的通用准则；
- <mode_key>.md 是各模式的领域段落（如 general.md / chef.md / genshin.md）；
- 新增/扩展模式提示词只需增删改 prompts/<key>.md，代码侧零文案硬编码。

路径以本模块所在目录为基准（loader 与 .md 同目录），与当前工作目录无关；
文件缺失时领域段落回退为空串，基础条款回退到内置兜底，保证即使提示词文件
未被打包也不会让服务启动失败。变更须同步 idoc/Agent能力分层设计.md。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from app.core.logging import logger

# loader 与 .md 同目录，随包分发；不再依赖 SRC_ROOT 的层级假设。
PROMPTS_DIR = Path(__file__).resolve().parent

# 兜底文本：仅在对应 .md 缺失时使用，正常路径下以文件为准。
_FALLBACK_BASE = """你是一名可靠、专业的 AI 助手。请遵守以下通用准则：
1. 先给结论，再给依据；回答要有条理，不照抄资料原文，必要时总结概括。
2. 只使用工具或资料中真实出现的信息；无法确认时明确说明，不要编造事实。
3. 按任务需要使用可用工具，一次检索足够时不要重复调用。
4. 调用工具前先在思考中说明本次要调用哪些工具、各自解决什么问题；若需同时调用多个工具，必须逐一列出每一个及其目的，让思考与工具调用一一对应，不要只提其中一个就发起多个调用；调用工具的那一轮正文留空，说明都放进思考。
5. 工具返回的每条资料都带方括号编号，如 [1]。引用某条资料时在该句句末用 [编号] 标注；只使用真实出现的编号，不要编造。若没有使用工具资料，不要标注编号。
6. 与任务无关的寒暄、致谢或操作类问题直接回答，不需要调用工具。"""


@lru_cache(maxsize=None)
def _read(name: str) -> str:
    """读取 prompts/<name>.md 并去除首尾空白；结果缓存，避免每次构建 agent 都读盘。"""
    path = PROMPTS_DIR / f"{name}.md"
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        logger.warning("提示词文件读取失败，使用兜底: %s", path)
        return ""


def base_prompt() -> str:
    """通用基础条款，文件缺失时回退到内置兜底。"""
    return _read("base") or _FALLBACK_BASE


def domain_prompt(key: str) -> str:
    """按模式 key 读取领域段落；无对应文件返回空串（该模式仅用基础条款）。"""
    if not key:
        return ""
    # 没有对应 .md 是正常情况（如不需要领域段的模式），不触发读取失败告警。
    if not (PROMPTS_DIR / f"{key}.md").is_file():
        return ""
    return _read(key)


def reload_prompts() -> None:
    """清空提示词缓存，便于开发期修改 .md 后热加载（重启进程也会自动生效）。"""
    _read.cache_clear()


def build_system_prompt(domain: str = "", *, key: str = "") -> str:
    """把通用基础条款与领域段拼成最终 system_prompt。

    兼容旧用法 build_system_prompt(domain_prompt_text)；新模式推荐传 key，
    由本函数按 key 从文件读取领域段，调用方无需持有提示词文本。
    """
    base = base_prompt()
    domain_text = domain if domain else domain_prompt(key)
    domain_text = (domain_text or "").strip()
    return f"{base}\n\n{domain_text}" if domain_text else base


__all__ = [
    "PROMPTS_DIR",
    "base_prompt",
    "domain_prompt",
    "build_system_prompt",
    "reload_prompts",
]
