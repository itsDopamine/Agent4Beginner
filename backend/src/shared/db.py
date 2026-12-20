"""统一运行时初始化：连接 + checkpointer + SessionStore。

把两份 agent 里重复的 sqlite3.connect + WAL + busy_timeout + SqliteSaver.setup
收敛为 create_runtime。_AsyncThreadSqliteSaver 从原神实现迁入，供所有模式共用；
checkpoint 与 SessionStore 用两条独立连接（长连接给 checkpointer，短连接给 store）。
"""

from __future__ import annotations

import asyncio
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from langgraph.checkpoint.sqlite import SqliteSaver

from shared.session_store import SessionStore


class AsyncThreadSqliteSaver(SqliteSaver):
    """在 SqliteSaver 上补齐异步接口：委托同步实现并放到线程池执行。

    astream/aget_state 需要异步 checkpointer；同步读取/删除供历史回放使用。
    """

    async def aget_tuple(self, config):
        return await asyncio.to_thread(self.get_tuple, config)

    async def aput(self, config, checkpoint, metadata, new_versions):
        return await asyncio.to_thread(
            self.put, config, checkpoint, metadata, new_versions
        )

    async def aput_writes(self, config, writes, task_id, task_path=""):
        await asyncio.to_thread(self.put_writes, config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id):
        await asyncio.to_thread(self.delete_thread, thread_id)

    async def alist(self, config, *, filter=None, before=None, limit=None):
        items = await asyncio.to_thread(
            lambda: list(self.list(config, filter=filter, before=before, limit=limit))
        )
        for item in items:
            yield item


@dataclass
class AgentRuntime:
    """进程级共享运行时：统一会话库上的 checkpointer 与会话存储。"""

    connection: sqlite3.Connection
    checkpointer: SqliteSaver
    session_store: SessionStore


def create_runtime(db_path: str | Path, *, busy_timeout: int = 10000) -> AgentRuntime:
    """构造一套共享运行时（幂等：同一进程只应调用一次）。"""
    connection = sqlite3.connect(str(db_path), check_same_thread=False)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute(f"PRAGMA busy_timeout={busy_timeout}")
    checkpointer = AsyncThreadSqliteSaver(connection)
    checkpointer.setup()
    session_store = SessionStore(db_path)
    return AgentRuntime(connection, checkpointer, session_store)


__all__ = ["AgentRuntime", "AsyncThreadSqliteSaver", "create_runtime"]
