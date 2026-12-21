"""Agent 运行时状态的单一事实源。

把 StreamState（流式翻译状态）与 ChatContext（模式上下文 dataclass）集中在此，
让流式翻译（translate_chunk）与历史回放（get_messages）共用同一结构，避免两处
state 漂移（见 idoc/后端项目结构优化方案 v2 §4.4）。

本模块只依赖标准库 dataclasses，零业务/框架依赖，杜绝循环 import。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class StreamState:
    """一次流式回答的翻译状态：用量累计、工具计时与正文分片。

    从 BaseMode.translate_chunk 抽出，便于基类与覆写 stream 的模式共用同一套翻译。
    """

    answer_parts: list[str] = field(default_factory=list)
    model: str = ""
    usage_by_call: dict[str, dict[str, int]] = field(default_factory=dict)
    call_started: dict[str, float] = field(default_factory=dict)
    pending_tools: dict[str, dict[str, Any]] = field(default_factory=dict)
    call_seq: int = 0

    # 一条 AI 消息的正文/思考先按 message id 累积，等 finish_reason 到达再结算归属：
    # 不同模型形态不同——有的工具消息正文为空，有的（如 deepseek）会在同一条工具消息里
    # 同时输出"正文导语+思考+工具调用"。若正文一到就当最终回答发，会造成思考与工具乱序。
    msg_id: str = ""
    msg_text: list[str] = field(default_factory=list)
    msg_reasoning: list[str] = field(default_factory=list)
    # 正文/思考在流式过程中按 token 实时下发；只有确认是工具消息时才需要撤回。
    # msg_has_tool_calls：本条消息是否出现工具调用（工具消息的正文是导语，不进正文区）。
    # live_streamed：本条消息是否已向前端实时下发过内容，供 finish 时判断是否需要 reset。
    msg_has_tool_calls: bool = False
    live_streamed: bool = False
    # 已结算但尚未被 tool-started 取走的内容（工具消息先 finish、后进入 tools 流）。
    settled_thinking: str = ""
    settled_note: str = ""

    # 思考按"模型一次输出"分组：一段 reasoning 连同它触发的一批工具调用构成一个批次，
    # 展示一次并关联该批全部工具，不把思考伪装成某一个步骤的私有说明。
    pending_reasoning: list[str] = field(default_factory=list)
    thought_batch_seq: int = 0
    current_batch_id: str = ""
    # 限流中间件注入的提示文档不应作为正文 emit 给用户；一旦命中即抑制后续文本。
    suppress_text: bool = False


@dataclass
class ChatContext:
    """考据模式的上下文（context_schema），随 astream 传给中间件链。

    原先定义在 app/agent/modes/genshin.py；归入 state 便于集中管理。字段名须与
    context_value/context_field 的读取口径一致。
    """

    user_id: str = ""
    agent: str = "genshin"
    extra_body: dict[str, Any] = field(default_factory=dict)


__all__ = ["StreamState", "ChatContext"]
