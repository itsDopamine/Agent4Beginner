"""会话摘要存储：会话列表由后端统一管理，不依赖客户端端口或访问地址。

消息正文仍由 LangGraph checkpoint 保存，这里只维护侧栏需要的
thread_id、标题、预览与时间（毫秒时间戳）。服务启动后首次查询会话列表时，
会把只存在于 checkpoints 表中的旧会话自动回填进来，换端口/换地址也不会丢。
"""

from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage

TITLE_MAX_LENGTH = 22
PREVIEW_MAX_LENGTH = 42
RENAME_MAX_LENGTH = 60
MESSAGE_TIME_KEY = "created_at"


def normalize_text(text: str) -> str:
    return " ".join(text.split())


def make_title(text: str) -> str:
    normalized = normalize_text(text)
    if not normalized:
        return ""
    if len(normalized) > TITLE_MAX_LENGTH:
        return normalized[:TITLE_MAX_LENGTH] + "…"
    return normalized


def make_preview(text: str) -> str:
    normalized = normalize_text(text)
    if not normalized:
        return ""
    if len(normalized) > PREVIEW_MAX_LENGTH:
        return normalized[:PREVIEW_MAX_LENGTH] + "…"
    return normalized


def content_to_text(content: Any) -> str:
    """从字符串或多模态内容块中提取正文。"""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                text = block.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return " ".join(parts)
    return ""


def parse_timestamp(value: Any) -> int:
    """把 checkpoint 的 ISO 时间或数字时间统一成毫秒时间戳。"""
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)
    if isinstance(value, (int, float)):
        return int(value * 1000) if value < 1_000_000_000_000 else int(value)
    if isinstance(value, str) and value.strip():
        raw = value.strip().replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return int(dt.timestamp() * 1000)
        except ValueError:
            pass
    return int(time.time() * 1000)


def now_ms() -> int:
    return int(time.time() * 1000)


def stamp_message_time(message: Any, timestamp: int | None = None) -> Any:
    """把毫秒时间戳写进消息自身元数据，随 checkpoint 一起持久化。"""
    additional = dict(getattr(message, "additional_kwargs", None) or {})
    if MESSAGE_TIME_KEY in additional:
        return message
    additional[MESSAGE_TIME_KEY] = timestamp if timestamp is not None else now_ms()
    return message.model_copy(update={"additional_kwargs": additional})


def message_timestamp(message: Any) -> int | None:
    """读取消息自身携带的毫秒时间戳。"""
    additional = getattr(message, "additional_kwargs", None)
    if not isinstance(additional, dict):
        return None
    value = additional.get(MESSAGE_TIME_KEY)
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    return parse_timestamp(value)


class MessageTimeMiddleware(AgentMiddleware):
    """模型返回后给最后一条 AI 消息写入时间，不再另建时间表。"""

    def after_model(self, state, runtime):
        messages = state.get("messages") or []
        if not messages:
            return None
        last = messages[-1]
        if not isinstance(last, AIMessage) or message_timestamp(last) is not None:
            return None
        return {"messages": [stamp_message_time(last)]}


def describe_from_history(
    history: Iterable[dict[str, Any]], timestamp: Any = None
) -> dict[str, Any] | None:
    """根据历史消息生成会话摘要；没有用户消息时返回 None。"""
    user_texts: list[str] = []
    user_times: list[int] = []
    for msg in history:
        if msg.get("role") != "user":
            continue
        text = content_to_text(msg.get("content")).strip()
        if text:
            user_texts.append(text)
            value = msg.get("timestamp")
            if isinstance(value, (int, float)):
                user_times.append(int(value))
    if not user_texts:
        return None
    ts = parse_timestamp(timestamp)
    return {
        "title": make_title(user_texts[0]),
        "preview": make_preview(user_texts[-1]),
        "created_at": user_times[0] if user_times else ts,
        "updated_at": ts,
    }


class SessionStore:
    """基于 SQLite 的会话摘要表；每个操作使用短连接，兼容并发写入。"""

    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        self._init_schema()

    @contextmanager
    def _connect(self):
        con = sqlite3.connect(self.db_path, timeout=5)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout=5000")
        try:
            yield con
            con.commit()
        finally:
            con.close()

    def _init_schema(self) -> None:
        with self._connect() as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS chat_sessions (
                    thread_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL DEFAULT '',
                    preview TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            con.execute(
                "CREATE INDEX IF NOT EXISTS idx_chat_sessions_updated "
                "ON chat_sessions(updated_at DESC)"
            )

    @staticmethod
    def _row_to_session(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "thread_id": row["thread_id"],
            "title": row["title"],
            "preview": row["preview"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_sessions(self) -> list[dict[str, Any]]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT thread_id, title, preview, created_at, updated_at "
                "FROM chat_sessions ORDER BY updated_at DESC, created_at DESC"
            ).fetchall()
        return [self._row_to_session(row) for row in rows]

    def get_session(self, thread_id: str) -> dict[str, Any] | None:
        with self._connect() as con:
            row = con.execute(
                "SELECT thread_id, title, preview, created_at, updated_at "
                "FROM chat_sessions WHERE thread_id = ?",
                (thread_id,),
            ).fetchone()
        return self._row_to_session(row) if row else None

    def record_message(
        self, thread_id: str, text: str, now: int | None = None
    ) -> dict[str, Any] | None:
        """记录一条用户消息：首次出现时建会话，之后刷新预览与更新时间。"""
        normalized = normalize_text(text)
        if not thread_id or not normalized:
            return None
        ts = now if now is not None else int(time.time() * 1000)
        title = make_title(normalized)
        preview = make_preview(normalized)
        with self._connect() as con:
            row = con.execute(
                "SELECT title FROM chat_sessions WHERE thread_id = ?", (thread_id,)
            ).fetchone()
            if row is None:
                con.execute(
                    "INSERT INTO chat_sessions "
                    "(thread_id, title, preview, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (thread_id, title, preview, ts, ts),
                )
            else:
                con.execute(
                    "UPDATE chat_sessions SET "
                    "title = CASE WHEN title = '' THEN ? ELSE title END, "
                    "preview = ?, updated_at = ? WHERE thread_id = ?",
                    (title, preview, ts, thread_id),
                )
        return self.get_session(thread_id)

    def rename_session(self, thread_id: str, title: str) -> dict[str, Any] | None:
        normalized = normalize_text(title)
        if not normalized:
            return None
        normalized = normalized[:RENAME_MAX_LENGTH]
        with self._connect() as con:
            cur = con.execute(
                "UPDATE chat_sessions SET title = ? WHERE thread_id = ?",
                (normalized, thread_id),
            )
            if cur.rowcount == 0:
                return None
        return self.get_session(thread_id)

    def delete_session(self, thread_id: str) -> bool:
        with self._connect() as con:
            cur = con.execute(
                "DELETE FROM chat_sessions WHERE thread_id = ?", (thread_id,)
            )
            return cur.rowcount > 0

    def backfill(self, describe: Callable[[str], dict[str, Any] | None]) -> int:
        """为已有 checkpoint 但缺少摘要的旧会话补建索引。"""
        with self._connect() as con:
            try:
                thread_ids = [
                    row["thread_id"]
                    for row in con.execute("SELECT DISTINCT thread_id FROM checkpoints")
                ]
            except sqlite3.OperationalError:
                thread_ids = []
            existing = {
                row["thread_id"]
                for row in con.execute("SELECT thread_id FROM chat_sessions")
            }
        created = 0
        for thread_id in thread_ids:
            if thread_id in existing:
                continue
            try:
                info = describe(thread_id)
            except Exception:
                info = None
            if not info:
                continue
            with self._connect() as con:
                cur = con.execute(
                    "INSERT OR IGNORE INTO chat_sessions "
                    "(thread_id, title, preview, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (
                        thread_id,
                        info["title"],
                        info["preview"],
                        info["created_at"],
                        info["updated_at"],
                    ),
                )
                created += cur.rowcount
        return created
