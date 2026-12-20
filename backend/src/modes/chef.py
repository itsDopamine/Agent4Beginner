"""私厨模式：覆盖人设 + 启用多模态图片输入 + 领域兜底文案。

继承基础工具（web_search）与基础中间件，仅声明差异。流式走模板方法默认 text。
"""

from dataclasses import replace

from modes.base import BASE_MODE_CONFIG, ModeConfig

CHEF_DOMAIN_PROMPT = """你是一名私人厨师。收到用户提供的食材照片或清单后，请按以下流程操作：
1. 识别和评估食材：若用户提供照片，先辨识所有可见食材，评估新鲜度与可用量，整理出"当前可用食材清单"。
2. 智能食谱检索：优先调用 web_search 工具，以"可用食材清单"为核心关键词查找可行菜谱。
3. 多维度评估与排序：从营养价值和制作难度两个维度量化打分并排序，简单且营养丰富的排名靠前。
4. 结构化方案输出：把排序后的食谱整理为结构清晰的建议报告，包含食谱信息、得分、推荐理由、参考图片。

请严格按流程，优先调用 web_search 搜索食谱，搜不到时再自己发挥。"""

CHEF_CONFIG: ModeConfig = replace(
    BASE_MODE_CONFIG,
    key="chef",
    title="AI 私人厨师",
    domain_prompt=CHEF_DOMAIN_PROMPT,
    enable_image=True,
    default_error="信息检索失败，试试看手动输入食物列表？",
)

__all__ = ["CHEF_CONFIG"]
