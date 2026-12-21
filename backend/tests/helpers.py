"""测试公共工具：临时目录、异步 checkpointer、可脚本化的假模型。"""

from __future__ import annotations

import asyncio
import shutil
import sqlite3
import tempfile
from pathlib import Path
from typing import Any, Callable, AsyncIterator

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from pydantic import PrivateAttr


class TempDirMixin:
    """为测试用例提供自动清理的临时目录。"""

    def make_temp_dir(self) -> Path:
        path = Path(tempfile.mkdtemp(prefix="agent0_test_"))
        self.addCleanup(lambda: shutil.rmtree(path, ignore_errors=True))
        return path


def make_checkpointer(db_path: Path):
    """创建临时异步 checkpointer，返回 (sqlite 连接, saver)。"""
    from app.core.db import AsyncThreadSqliteSaver as _AsyncThreadSqliteSaver

    con = sqlite3.connect(str(db_path), check_same_thread=False)
    saver = _AsyncThreadSqliteSaver(con)
    saver.setup()
    return con, saver


class EchoModel(BaseChatModel):
    """固定回复的模型替身，可选携带 usage_metadata。"""

    reply: str = ""
    calls: int = 0
    usage: dict[str, int] | None = None

    @property
    def _llm_type(self) -> str:
        return "echo"

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self.bind(tools=tools)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls += 1
        text = self.reply or f"回复{self.calls}: 共{len(messages)}条"
        if self.usage:
            message = AIMessage(content=text, usage_metadata=self.usage)
        else:
            message = AIMessage(content=text)
        return ChatResult(generations=[ChatGeneration(message=message)])


class SlowStreamModel(BaseChatModel):
    """慢速流式模型替身：逐段输出并等待，用于取消与超时测试。"""

    chunks: list[str] = ["第一段", "第二段", "第三段"]
    delay: float = 0.2
    calls: int = 0

    @property
    def _llm_type(self) -> str:
        return "slow-stream"

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self.bind(tools=tools)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls += 1
        return ChatResult(
            generations=[
                ChatGeneration(message=AIMessage(content="".join(self.chunks)))
            ]
        )

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        self.calls += 1
        for part in self.chunks:
            yield ChatGenerationChunk(message=AIMessageChunk(content=part))
            await asyncio.sleep(self.delay)


class ToolCallModel(BaseChatModel):
    """按消息历史决定继续调用工具或给出最终回答的模型替身。

    mode="always_tool"：每次模型调用都请求工具（用于触发模型调用上限）。
    mode="once"：看到工具结果后直接给出最终回答。
    mode="until_limit_notice"：看到工具上限提示后收尾（用于触发工具调用上限）。
    """

    mode: str = "always_tool"
    calls: int = 0

    @property
    def _llm_type(self) -> str:
        return "tool-call"

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self.bind(tools=tools)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls += 1
        tool_messages = [m for m in messages if isinstance(m, ToolMessage)]
        if (
            (self.mode == "once" and tool_messages)
            or (
                self.mode == "until_limit_notice"
                and tool_messages
                and str(tool_messages[-1].content).startswith("Tool call limit exceeded")
            )
        ):
            return ChatResult(
                generations=[
                    ChatGeneration(message=AIMessage(content="最终回答：已有资料足够"))
                ]
            )
        message = AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "retrieve_lore",
                    "args": {"query": "测试检索"},
                    "id": f"call_{self.calls}",
                    "type": "tool_call",
                }
            ],
        )
        return ChatResult(generations=[ChatGeneration(message=message)])


class FailingModel(BaseChatModel):
    """模拟模型调用异常；error_kind 控制异常类型。"""

    error_kind: str = "connection"
    calls: int = 0

    @property
    def _llm_type(self) -> str:
        return "failing"

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self.bind(tools=tools)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls += 1
        if self.error_kind == "timeout":
            raise TimeoutError("fake timeout")
        import httpx
        import openai

        request = httpx.Request("POST", "https://example.invalid/chat")
        if self.error_kind == "connection":
            raise openai.APIConnectionError(request=request)
        raise RuntimeError("unexpected failure")


def fake_retrieve_lore_tool(calls: list[dict[str, Any]] | None = None):
    """构造一个不访问知识库的 retrieve_lore 替身工具。"""
    from langchain_core.tools import tool

    @tool("retrieve_lore", response_format="content_and_artifact")
    async def fake_retrieve_lore(query: str) -> tuple[str, dict[str, Any]]:
        """检索本地知识库（测试替身）。"""
        if calls is not None:
            calls.append({"query": query})
        return (
            "【1】来源：测试.pdf（p.3）\n测试资料正文",
            {
                "sources": [
                    {
                        "source": "测试.pdf",
                        "location": "p.3",
                        "doc_type": "pdf",
                        "page": 3,
                        "snippet": "测试资料正文",
                    }
                ]
            },
        )

    return fake_retrieve_lore
