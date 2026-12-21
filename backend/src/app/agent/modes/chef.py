"""私厨模式：覆盖人设 + 启用多模态图片输入 + 领域兜底文案。

继承基础工具（web_search）与基础中间件，仅声明差异；流式走基类默认的结构化事件流。
"""

from dataclasses import replace

from app.agent.base import BASE_MODE_CONFIG, ModeConfig

# 领域提示词从 prompts/chef.md 加载，由 key 驱动；改文案只改 .md，不动代码。
CHEF_CONFIG: ModeConfig = replace(
    BASE_MODE_CONFIG,
    key="chef",
    title="AI 私人厨师",
    enable_image=True,
    default_error="信息检索失败，试试看手动输入食物列表？",
)

__all__ = ["CHEF_CONFIG"]
