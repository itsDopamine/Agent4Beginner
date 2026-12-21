"""一次性迁移：把私厨/原神两个会话库合并到统一 sessions.db。

策略（幂等、可重复执行校验）：
- 备份目标库（若已有数据），再在目标库补建 schema（交给 SessionStore）。
- 用 ATTACH 逐个源库，把 checkpoints/writes/chat_sessions/session_messages/thread_summaries
  迁到目标库；所有 thread_id 加来源前缀（chef:/lore:）保证全局唯一；
  session_messages 的 agent 列填来源模式。
- app_meta 的继承标记合并（源库已标记则目标库标记，防止二次继承）。
- 用 migration_meta 表记录已迁移的源，重复执行自动跳过。

用法：cd backend && uv run python scripts/migrate_unify.py
"""

from __future__ import annotations

import shutil
import sqlite3
import sys
import time
from pathlib import Path

import os

BACKEND_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = BACKEND_ROOT / "src"

# 迁移源库归档在 src/data/legacy/，仍可用环境变量覆盖。
CHEF_DB = Path(os.getenv("CHEF_DB_PATH")) if os.getenv("CHEF_DB_PATH") else (
    SRC_ROOT / "data" / "legacy" / "personal_chief.db"
)
LORE_DB = Path(os.getenv("LORE_DB_PATH")) if os.getenv("LORE_DB_PATH") else (
    SRC_ROOT / "data" / "legacy" / "genshin_chat.db"
)
TARGET_DB = Path(os.getenv("TARGET_DB_PATH")) if os.getenv("TARGET_DB_PATH") else (
    SRC_ROOT / "data" / "sessions.db"
)

# 要迁移的表（thread_id 需加前缀的在此列出）
THREAD_TABLES = ["checkpoints", "writes", "chat_sessions", "session_messages", "thread_summaries"]


def table_exists(con: sqlite3.Connection, name: str) -> bool:
    """支持 'src.table' 形式检查 ATTACH 库里的表。"""
    if "." in name:
        schema, table = name.split(".", 1)
        return (
            con.execute(
                f"SELECT 1 FROM {schema}.sqlite_master WHERE type='table' AND name=?",
                (table,),
            ).fetchone()
            is not None
        )
    return (
        con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
        ).fetchone()
        is not None
    )


def columns(con: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in con.execute(f"PRAGMA table_info({table})").fetchall()}


def ensure_schema() -> None:
    """用 create_runtime 在目标库补建完整 schema：checkpointer 表 + SessionStore 表。"""
    sys.path.insert(0, str(SRC_ROOT))
    from app.core.db import create_runtime

    runtime = create_runtime(TARGET_DB)
    runtime.connection.close()


def backup_target() -> Path | None:
    if not TARGET_DB.exists():
        return None
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = TARGET_DB.with_name(f"sessions.db.bak-{stamp}")
    shutil.copy2(TARGET_DB, backup)
    return backup


def migration_state(con: sqlite3.Connection) -> set[str]:
    if not table_exists(con, "migration_meta"):
        return set()
    return {row[0] for row in con.execute("SELECT source_key FROM migration_meta")}


def mark_migrated(con: sqlite3.Connection, source_key: str) -> None:
    con.execute(
        "CREATE TABLE IF NOT EXISTS migration_meta ("
        "source_key TEXT PRIMARY KEY, migrated_at INTEGER NOT NULL)"
    )
    con.execute(
        "INSERT OR REPLACE INTO migration_meta (source_key, migrated_at) VALUES (?, ?)",
        (source_key, int(time.time() * 1000)),
    )


def migrate_source(con: sqlite3.Connection, source: Path, prefix: str, key: str) -> dict[str, int]:
    """把一个源库迁入目标库（在事务内）。返回各表迁移行数。"""
    if not source.exists():
        print(f"  [跳过] 源库不存在：{source}")
        return {}
    con.execute("ATTACH DATABASE ? AS src", (str(source),))
    counts: dict[str, int] = {}
    try:
        con.execute("BEGIN")
        for table in THREAD_TABLES:
            if not table_exists(con, f"src.{table}") and not table_exists(con, table):
                continue
            src_table = f"src.{table}"

            if table == "checkpoints":
                con.execute(
                    "INSERT OR IGNORE INTO checkpoints "
                    "(thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id, type, checkpoint, metadata) "
                    "SELECT ? || thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id, type, checkpoint, metadata "
                    "FROM src.checkpoints",
                    (prefix,),
                )
            elif table == "writes":
                # parent_checkpoint_id 不在 writes 表；writes 主键含 thread_id
                con.execute(
                    "INSERT OR IGNORE INTO writes "
                    "(thread_id, checkpoint_ns, checkpoint_id, task_id, task_path, idx, channel, type, value) "
                    "SELECT ? || thread_id, checkpoint_ns, checkpoint_id, task_id, task_path, idx, channel, type, value "
                    "FROM src.writes",
                    (prefix,),
                )
            elif table == "chat_sessions":
                con.execute(
                    "INSERT OR IGNORE INTO chat_sessions "
                    "(thread_id, user_id, title, preview, created_at, updated_at) "
                    "SELECT ? || thread_id, user_id, title, preview, created_at, updated_at "
                    "FROM src.chat_sessions",
                    (prefix,),
                )
            elif table == "session_messages":
                con.execute(
                    "INSERT INTO session_messages "
                    "(user_id, thread_id, agent, role, content, created_at) "
                    "SELECT user_id, ? || thread_id, ?, role, content, created_at "
                    "FROM src.session_messages",
                    (prefix, key),
                )
            elif table == "thread_summaries":
                con.execute(
                    "INSERT OR IGNORE INTO thread_summaries "
                    "(thread_id, agent, user_id, summary, covered_count, model, updated_at) "
                    "SELECT ? || thread_id, ?, user_id, summary, covered_count, model, updated_at "
                    "FROM src.thread_summaries",
                    (prefix, key),
                )
            counts[table] = con.execute(
                f"SELECT COUNT(*) FROM {src_table}"
            ).fetchone()[0]

        # 合并 app_meta 的继承标记：源库已有则目标库也标记。
        if table_exists(con, "src.app_meta"):
            for meta_key, meta_value in con.execute(
                "SELECT key, value FROM src.app_meta"
            ).fetchall():
                if meta_key.endswith("claimed_at") or "legacy" in meta_key:
                    con.execute(
                        "INSERT OR IGNORE INTO app_meta (key, value) VALUES (?, ?)",
                        (meta_key, meta_value),
                    )
        mark_migrated(con, key)
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.execute("DETACH DATABASE src")
    return counts


def main() -> None:
    TARGET_DB.parent.mkdir(parents=True, exist_ok=True)
    backup = backup_target()
    if backup:
        print(f"已备份目标库：{backup}")

    ensure_schema()
    con = sqlite3.connect(TARGET_DB, timeout=10)
    con.execute("PRAGMA busy_timeout=10000")
    con.execute("PRAGMA journal_mode=WAL")
    try:
        done = migration_state(con)
        sources = [(CHEF_DB, "chef:", "chef"), (LORE_DB, "lore:", "lore")]
        for source, prefix, key in sources:
            if key in done:
                print(f"  [跳过] {key} 已迁移")
                continue
            print(f"  迁移 {key} <- {source.name}")
            counts = migrate_source(con, source, prefix, key)
            print(f"    行数：{counts}")

        print("\n迁移后目标库行数：")
        for table in ["checkpoints", "writes", "chat_sessions", "session_messages", "thread_summaries", "app_meta"]:
            if table_exists(con, table):
                print(f"  {table}: {con.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]}")
        # 校验 thread_id 均带前缀
        sample = con.execute("SELECT DISTINCT thread_id FROM chat_sessions LIMIT 10").fetchall()
        print("  chat_sessions thread_id 样例：", [r[0] for r in sample])
    finally:
        con.close()
    print("\n迁移完成。原源库保留未删除，确认无误后可手动归档。")


if __name__ == "__main__":
    main()
