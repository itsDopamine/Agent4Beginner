"""共享会话存储：会话摘要、消息搜索索引、用户维度隔离、滚动摘要与迁移。

消息正文仍由 LangGraph checkpoint 保存；这里维护侧栏会话摘要、可检索的消息
索引（session_messages）、会话级上下文摘要（thread_summaries）与全局元数据。
每个操作使用短连接，兼容并发写入。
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
MESSAGE_INDEX_MAX_CHARS = 4000
MESSAGE_TIME_KEY = "created_at"
LEGACY_USER_ID = "legacy"
# 首个注册账号继承旧数据的一次性标记；不复用旧版匿名继承的 legacy_claimed_at，
# 这样旧库里已被匿名 Cookie 领走的数据也能在首次注册时收归账号。
LEGACY_CLAIMED_KEY = "account_legacy_claimed_at"


class SessionOwnershipError(PermissionError):
    """会话已存在但属于其他用户。"""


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
            elif isinstance(block, dict) and block.get("type") in ("text", "text_delta"):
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
        raw = value.strip()
        # ISO 8601 的 UTC 后缀 Z 只在结尾有效；局部替换会破坏正文中的其他 Z。
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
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


def _stamp_last_ai_message(state: dict[str, Any]) -> dict[str, Any] | None:
    messages = state.get("messages") or []
    if not messages:
        return None
    last = messages[-1]
    if not isinstance(last, AIMessage) or message_timestamp(last) is not None:
        return None
    return {"messages": [stamp_message_time(last)]}


class MessageTimeMiddleware(AgentMiddleware):
    """模型返回后给最后一条 AI 消息写入时间，不再另建时间表。"""

    def after_model(self, state, runtime):
        return _stamp_last_ai_message(state)

    async def aafter_model(self, state, runtime):
        return _stamp_last_ai_message(state)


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


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _table_exists(con: sqlite3.Connection, name: str) -> bool:
    return (
        con.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
        ).fetchone()
        is not None
    )


def _claim_legacy_conn(
    con: sqlite3.Connection,
    user_id: str,
    now: int | None = None,
    *,
    include_anonymous: bool = False,
) -> int:
    """在已存在的事务连接里把旧数据一次性转给 user_id。"""
    claimed = con.execute(
        "SELECT value FROM app_meta WHERE key = ?", (LEGACY_CLAIMED_KEY,)
    ).fetchone()
    if claimed is not None:
        return 0
    if include_anonymous:
        cur = con.execute(
            "UPDATE chat_sessions SET user_id = ? WHERE user_id != ?",
            (user_id, user_id),
        )
        if _table_exists(con, "session_messages"):
            con.execute(
                "UPDATE session_messages SET user_id = ? WHERE user_id != ?",
                (user_id, user_id),
            )
        if _table_exists(con, "thread_summaries"):
            con.execute(
                "UPDATE thread_summaries SET user_id = ? WHERE user_id != ?",
                (user_id, user_id),
            )
    else:
        cur = con.execute(
            "UPDATE chat_sessions SET user_id = ? WHERE user_id = ?",
            (user_id, LEGACY_USER_ID),
        )
        if _table_exists(con, "session_messages"):
            con.execute(
                "UPDATE session_messages SET user_id = ? WHERE user_id = ?",
                (user_id, LEGACY_USER_ID),
            )
        if _table_exists(con, "thread_summaries"):
            con.execute(
                "UPDATE thread_summaries SET user_id = ? WHERE user_id = ?",
                (user_id, LEGACY_USER_ID),
            )
    con.execute(
        "INSERT OR REPLACE INTO app_meta (key, value) VALUES (?, ?)",
        (LEGACY_CLAIMED_KEY, str(now if now is not None else now_ms())),
    )
    return cur.rowcount


def claim_legacy_sessions(
    db_path: str | Path,
    user_id: str,
    now: int | None = None,
    *,
    include_anonymous: bool = False,
) -> int:
    """不加载完整 SessionStore，直接打开已有会话库完成首次账号继承。

    include_anonymous=True 用于首个注册账号：把旧版 legacy 行以及匿名 Cookie
    名下的全部历史会话/消息索引/摘要转给该账号。
    """
    if not user_id:
        return 0
    path = Path(db_path)
    if not path.exists():
        return 0
    con = sqlite3.connect(str(path), timeout=5, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=5000")
    try:
        if not _table_exists(con, "chat_sessions"):
            return 0
        con.execute("BEGIN IMMEDIATE")
        try:
            if not _table_exists(con, "app_meta"):
                con.execute(
                    "CREATE TABLE app_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL DEFAULT '')"
                )
            count = _claim_legacy_conn(
                con, user_id, now=now, include_anonymous=include_anonymous
            )
            con.execute("COMMIT")
            return count
        except BaseException:
            con.execute("ROLLBACK")
            raise
    finally:
        con.close()


def merge_guest_sessions(
    db_path: str | Path, source_user_id: str, target_user_id: str
) -> int:
    """把游客名下的会话迁移到账号；thread_id 冲突的会话保持不动，避免串数据。"""
    if not source_user_id or not target_user_id or source_user_id == target_user_id:
        return 0
    path = Path(db_path)
    if not path.exists():
        return 0
    con = sqlite3.connect(str(path), timeout=5, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=5000")
    try:
        if not _table_exists(con, "chat_sessions"):
            return 0
        con.execute("BEGIN IMMEDIATE")
        try:
            rows = con.execute(
                "SELECT thread_id FROM chat_sessions WHERE user_id = ? "
                "AND thread_id NOT IN ("
                "SELECT thread_id FROM chat_sessions WHERE user_id = ?)",
                (source_user_id, target_user_id),
            ).fetchall()
            thread_ids = [row["thread_id"] for row in rows]
            if thread_ids:
                placeholders = ",".join("?" for _ in thread_ids)
                params: list[Any] = [target_user_id, source_user_id, *thread_ids]
                con.execute(
                    "UPDATE chat_sessions SET user_id = ? "
                    f"WHERE user_id = ? AND thread_id IN ({placeholders})",
                    params,
                )
                if _table_exists(con, "session_messages"):
                    con.execute(
                        "UPDATE session_messages SET user_id = ? "
                        f"WHERE user_id = ? AND thread_id IN ({placeholders})",
                        params,
                    )
                if _table_exists(con, "thread_summaries"):
                    con.execute(
                        "UPDATE thread_summaries SET user_id = ? "
                        f"WHERE user_id = ? AND thread_id IN ({placeholders})",
                        params,
                    )
            con.execute("COMMIT")
            return len(thread_ids)
        except BaseException:
            con.execute("ROLLBACK")
            raise
    finally:
        con.close()


class SessionStore:
    """基于 SQLite 的会话元数据/搜索索引/摘要存储。"""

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
                    user_id TEXT NOT NULL DEFAULT 'legacy',
                    title TEXT NOT NULL DEFAULT '',
                    preview TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            columns = {
                row["name"]
                for row in con.execute("PRAGMA table_info(chat_sessions)").fetchall()
            }
            if "user_id" not in columns:
                con.execute(
                    "ALTER TABLE chat_sessions ADD COLUMN user_id TEXT NOT NULL DEFAULT 'legacy'"
                )
            con.execute(
                "CREATE INDEX IF NOT EXISTS idx_chat_sessions_updated "
                "ON chat_sessions(updated_at DESC)"
            )
            con.execute(
                "CREATE INDEX IF NOT EXISTS idx_chat_sessions_user_updated "
                "ON chat_sessions(user_id, updated_at DESC)"
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS session_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    thread_id TEXT NOT NULL,
                    agent TEXT NOT NULL DEFAULT 'general',
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                )
                """
            )
            # 旧库兼容：session_messages 若无 agent 列则补列（默认 general）。
            sm_columns = {
                row["name"]
                for row in con.execute("PRAGMA table_info(session_messages)").fetchall()
            }
            if "agent" not in sm_columns:
                con.execute(
                    "ALTER TABLE session_messages ADD COLUMN agent TEXT NOT NULL DEFAULT 'general'"
                )
            con.execute(
                "CREATE INDEX IF NOT EXISTS idx_session_messages_user_thread "
                "ON session_messages(user_id, thread_id)"
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS thread_summaries (
                    thread_id TEXT NOT NULL,
                    agent TEXT NOT NULL DEFAULT 'general',
                    user_id TEXT NOT NULL,
                    summary TEXT NOT NULL DEFAULT '',
                    covered_count INTEGER NOT NULL DEFAULT 0,
                    model TEXT NOT NULL DEFAULT '',
                    updated_at INTEGER NOT NULL,
                    PRIMARY KEY (thread_id, agent)
                )
                """
            )
            # 旧库兼容：thread_summaries 旧主键仅 thread_id，需重建为 (thread_id, agent)。
            ts_columns = {
                row["name"]
                for row in con.execute("PRAGMA table_info(thread_summaries)").fetchall()
            }
            if "agent" not in ts_columns:
                con.execute("ALTER TABLE thread_summaries RENAME TO thread_summaries_old")
                con.execute(
                    """
                    CREATE TABLE thread_summaries (
                        thread_id TEXT NOT NULL,
                        agent TEXT NOT NULL DEFAULT 'general',
                        user_id TEXT NOT NULL,
                        summary TEXT NOT NULL DEFAULT '',
                        covered_count INTEGER NOT NULL DEFAULT 0,
                        model TEXT NOT NULL DEFAULT '',
                        updated_at INTEGER NOT NULL,
                        PRIMARY KEY (thread_id, agent)
                    )
                    """
                )
                con.execute(
                    "INSERT OR IGNORE INTO thread_summaries "
                    "(thread_id, agent, user_id, summary, covered_count, model, updated_at) "
                    "SELECT thread_id, 'general', user_id, summary, covered_count, model, updated_at "
                    "FROM thread_summaries_old"
                )
                con.execute("DROP TABLE thread_summaries_old")
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS app_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL DEFAULT ''
                )
                """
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

    def claim_legacy(
        self,
        user_id: str,
        now: int | None = None,
        *,
        include_anonymous: bool = False,
    ) -> int:
        """把旧数据一次性继承给指定用户（include_anonymous 时包含匿名历史）。"""
        with self._connect() as con:
            return _claim_legacy_conn(
                con, user_id, now=now, include_anonymous=include_anonymous
            )

    def list_sessions(
        self,
        user_id: str,
        query: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        conditions = ["s.user_id = ?"]
        params: list[Any] = [user_id]
        keyword = normalize_text(query or "")
        if keyword:
            pattern = f"%{_escape_like(keyword)}%"
            conditions.append(
                "("
                "s.title LIKE ? ESCAPE '\\' OR s.preview LIKE ? ESCAPE '\\' OR EXISTS ("
                "SELECT 1 FROM session_messages m "
                "WHERE m.user_id = s.user_id AND m.thread_id = s.thread_id "
                "AND m.content LIKE ? ESCAPE '\\'))"
            )
            params.extend([pattern, pattern, pattern])
        sql = (
            "SELECT s.thread_id, s.title, s.preview, s.created_at, s.updated_at "
            "FROM chat_sessions s WHERE "
            + " AND ".join(conditions)
            + " ORDER BY s.updated_at DESC, s.created_at DESC"
        )
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            params.extend([max(0, int(limit)), max(0, int(offset))])
        elif offset:
            sql += " LIMIT -1 OFFSET ?"
            params.append(max(0, int(offset)))
        with self._connect() as con:
            rows = con.execute(sql, params).fetchall()
        return [self._row_to_session(row) for row in rows]

    def get_session(self, user_id: str, thread_id: str) -> dict[str, Any] | None:
        with self._connect() as con:
            row = con.execute(
                "SELECT thread_id, title, preview, created_at, updated_at "
                "FROM chat_sessions WHERE thread_id = ? AND user_id = ?",
                (thread_id, user_id),
            ).fetchone()
        return self._row_to_session(row) if row else None

    def record_message(
        self,
        user_id: str,
        thread_id: str,
        text: str,
        now: int | None = None,
        agent: str = "general",
    ) -> dict[str, Any] | None:
        """记录一条用户消息：建会话/刷新预览，并写入用户消息索引。"""
        normalized = normalize_text(text)
        if not user_id or not thread_id or not normalized:
            return None
        agent = (agent or "general").strip() or "general"
        ts = now if now is not None else int(time.time() * 1000)
        title = make_title(normalized)
        preview = make_preview(normalized)
        with self._connect() as con:
            row = con.execute(
                "SELECT title, user_id FROM chat_sessions WHERE thread_id = ?",
                (thread_id,),
            ).fetchone()
            if row is None:
                con.execute(
                    "INSERT INTO chat_sessions "
                    "(thread_id, user_id, title, preview, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (thread_id, user_id, title, preview, ts, ts),
                )
            else:
                if row["user_id"] != user_id:
                    raise SessionOwnershipError(thread_id)
                con.execute(
                    "UPDATE chat_sessions SET "
                    "title = CASE WHEN title = '' THEN ? ELSE title END, "
                    "preview = ?, updated_at = ? WHERE thread_id = ?",
                    (title, preview, ts, thread_id),
                )
            con.execute(
                "INSERT INTO session_messages "
                "(user_id, thread_id, agent, role, content, created_at) "
                "VALUES (?, ?, ?, 'user', ?, ?)",
                (
                    user_id,
                    thread_id,
                    agent,
                    normalized[:MESSAGE_INDEX_MAX_CHARS],
                    ts,
                ),
            )
        return self.get_session(user_id, thread_id)

    def record_answer(
        self,
        user_id: str,
        thread_id: str,
        text: str,
        now: int | None = None,
        agent: str = "general",
    ) -> bool:
        """记录已完成的助手回答索引；会话不存在或不属于当前用户时返回 False。"""
        normalized = normalize_text(text)
        if not user_id or not thread_id or not normalized:
            return False
        agent = (agent or "general").strip() or "general"
        ts = now if now is not None else int(time.time() * 1000)
        with self._connect() as con:
            row = con.execute(
                "SELECT 1 FROM chat_sessions WHERE thread_id = ? AND user_id = ?",
                (thread_id, user_id),
            ).fetchone()
            if row is None:
                return False
            con.execute(
                "INSERT INTO session_messages "
                "(user_id, thread_id, agent, role, content, created_at) "
                "VALUES (?, ?, ?, 'assistant', ?, ?)",
                (
                    user_id,
                    thread_id,
                    agent,
                    normalized[:MESSAGE_INDEX_MAX_CHARS],
                    ts,
                ),
            )
            con.execute(
                "UPDATE chat_sessions SET updated_at = ? WHERE thread_id = ? AND user_id = ?",
                (ts, thread_id, user_id),
            )
        return True

    def delete_answers_for_latest_turn(self, user_id: str, thread_id: str) -> int:
        """删除本轮（最后一条用户消息之后）的助手回答索引，供重新生成使用。"""
        with self._connect() as con:
            owned = con.execute(
                "SELECT 1 FROM chat_sessions WHERE thread_id = ? AND user_id = ?",
                (thread_id, user_id),
            ).fetchone()
            if owned is None:
                return 0
            last_user = con.execute(
                "SELECT MAX(id) AS last_id FROM session_messages "
                "WHERE user_id = ? AND thread_id = ? AND role = 'user'",
                (user_id, thread_id),
            ).fetchone()
            last_id = last_user["last_id"] if last_user else None
            if last_id is None:
                return 0
            cur = con.execute(
                "DELETE FROM session_messages "
                "WHERE user_id = ? AND thread_id = ? AND role = 'assistant' AND id > ?",
                (user_id, thread_id, last_id),
            )
            return cur.rowcount

    def rename_session(
        self, user_id: str, thread_id: str, title: str
    ) -> dict[str, Any] | None:
        normalized = normalize_text(title)
        if not normalized:
            return None
        normalized = normalized[:RENAME_MAX_LENGTH]
        with self._connect() as con:
            cur = con.execute(
                "UPDATE chat_sessions SET title = ? WHERE thread_id = ? AND user_id = ?",
                (normalized, thread_id, user_id),
            )
            if cur.rowcount == 0:
                return None
        return self.get_session(user_id, thread_id)

    def delete_session(self, user_id: str, thread_id: str) -> bool:
        with self._connect() as con:
            owned = con.execute(
                "SELECT 1 FROM chat_sessions WHERE thread_id = ? AND user_id = ?",
                (thread_id, user_id),
            ).fetchone()
            if owned is None:
                return False
            con.execute(
                "DELETE FROM session_messages WHERE user_id = ? AND thread_id = ?",
                (user_id, thread_id),
            )
            con.execute(
                "DELETE FROM thread_summaries WHERE thread_id = ? AND user_id = ?",
                (thread_id, user_id),
            )
            con.execute(
                "DELETE FROM chat_sessions WHERE thread_id = ? AND user_id = ?",
                (thread_id, user_id),
            )
            return True

    def backfill(self, describe: Callable[[str], dict[str, Any] | None], user_id: str) -> int:
        """为缺少摘要的旧 checkpoint 补建会话（仅对当前用户可见）。"""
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
                    "(thread_id, user_id, title, preview, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        thread_id,
                        user_id,
                        info["title"],
                        info["preview"],
                        info["created_at"],
                        info["updated_at"],
                    ),
                )
                created += cur.rowcount
        return created

    def backfill_messages(
        self,
        user_id: str,
        load_history: Callable[[str], list[dict[str, Any]]],
    ) -> int:
        """为当前用户缺少消息索引的旧会话补建可搜索内容。"""
        with self._connect() as con:
            thread_ids = [
                row["thread_id"]
                for row in con.execute(
                    "SELECT s.thread_id FROM chat_sessions s "
                    "WHERE s.user_id = ? AND NOT EXISTS ("
                    "SELECT 1 FROM session_messages m "
                    "WHERE m.user_id = s.user_id AND m.thread_id = s.thread_id)",
                    (user_id,),
                )
            ]
        inserted = 0
        for thread_id in thread_ids:
            try:
                history = load_history(thread_id)
            except Exception:
                continue
            rows = []
            for msg in history or []:
                role = msg.get("role")
                if role not in ("user", "assistant"):
                    continue
                text = normalize_text(content_to_text(msg.get("content")))
                if not text:
                    continue
                ts = msg.get("timestamp")
                created_at = int(ts) if isinstance(ts, (int, float)) else now_ms()
                msg_agent = str(msg.get("agent") or "general").strip() or "general"
                rows.append(
                    (
                        user_id,
                        thread_id,
                        msg_agent,
                        role,
                        text[:MESSAGE_INDEX_MAX_CHARS],
                        created_at,
                    )
                )
            if not rows:
                continue
            with self._connect() as con:
                owned = con.execute(
                    "SELECT 1 FROM chat_sessions WHERE thread_id = ? AND user_id = ?",
                    (thread_id, user_id),
                ).fetchone()
                if owned is None:
                    continue
                con.execute(
                    "DELETE FROM session_messages WHERE user_id = ? AND thread_id = ?",
                    (user_id, thread_id),
                )
                con.executemany(
                    "INSERT INTO session_messages "
                    "(user_id, thread_id, agent, role, content, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    rows,
                )
                inserted += len(rows)
        return inserted

    def get_summary(
        self, user_id: str, thread_id: str, agent: str = "general"
    ) -> dict[str, Any] | None:
        agent = (agent or "general").strip() or "general"
        with self._connect() as con:
            row = con.execute(
                "SELECT summary, covered_count, model, updated_at FROM thread_summaries "
                "WHERE thread_id = ? AND agent = ? AND user_id = ?",
                (thread_id, agent, user_id),
            ).fetchone()
        if row is None:
            return None
        return {
            "summary": row["summary"],
            "covered_count": int(row["covered_count"]),
            "model": row["model"],
            "updated_at": row["updated_at"],
        }

    def save_summary(
        self,
        user_id: str,
        thread_id: str,
        summary: str,
        covered_count: int,
        model: str = "",
        now: int | None = None,
        agent: str = "general",
    ) -> None:
        agent = (agent or "general").strip() or "general"
        ts = now if now is not None else now_ms()
        with self._connect() as con:
            con.execute(
                "INSERT INTO thread_summaries "
                "(thread_id, agent, user_id, summary, covered_count, model, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(thread_id, agent) DO UPDATE SET "
                "user_id = excluded.user_id, summary = excluded.summary, "
                "covered_count = excluded.covered_count, model = excluded.model, "
                "updated_at = excluded.updated_at",
                (thread_id, agent, user_id, summary, max(0, int(covered_count)), model, ts),
            )


__all__ = [
    "LEGACY_CLAIMED_KEY",
    "LEGACY_USER_ID",
    "MESSAGE_INDEX_MAX_CHARS",
    "MessageTimeMiddleware",
    "PREVIEW_MAX_LENGTH",
    "RENAME_MAX_LENGTH",
    "SessionOwnershipError",
    "SessionStore",
    "TITLE_MAX_LENGTH",
    "claim_legacy_sessions",
    "content_to_text",
    "describe_from_history",
    "make_preview",
    "make_title",
    "merge_guest_sessions",
    "message_timestamp",
    "normalize_text",
    "now_ms",
    "parse_timestamp",
    "stamp_message_time",
]
