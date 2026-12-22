"""一次性迁移：把 checkpoint / writes 的裸 thread_id 改成「用户 + 会话」复合键。

背景
----
checkpoint / writes 两张表由 LangGraph 的 SqliteSaver 管理，只有 thread_id 一个键，
没有用户维度。不同用户只要 thread_id 相同就会读到彼此的会话正文——这是跨用户
数据泄漏的根因。修复方案是把存储键换成 `用户ID::会话ID`（见 app/core/thread_key.py），
本脚本负责把**历史数据**从旧模型规整到新模型。

用法
----
    cd backend
    # 先看迁移计划（默认 dry-run，不写库）
    uv run python scripts/migrate_user_scope.py
    # 确认无误后真正执行
    uv run python scripts/migrate_user_scope.py --apply

归属判定
--------
裸 thread_id 的归属按以下顺序回溯，取到即止：
1. chat_sessions 里该 thread_id 的 user_id；
2. session_messages 里该 thread_id 最近一条消息的 user_id；
3. 都没有 → 归到 legacy（首个注册账号会在注册时一次性继承）。

业务表（chat_sessions / thread_summaries）的主键升级由 SessionStore._init_schema
在应用启动时自动完成，本脚本不重复处理。
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT / "src"))

from app.core.session_store import (  # noqa: E402
    LEGACY_USER_ID,
    rebind_checkpoint_threads,
)
from app.core.thread_key import scoped_thread_id  # noqa: E402

DEFAULT_DB_PATH = BACKEND_ROOT / "src" / "data" / "sessions.db"


def _table_exists(con: sqlite3.Connection, name: str) -> bool:
    return (
        con.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
        ).fetchone()
        is not None
    )


def _resolve_owner(con: sqlite3.Connection, thread_id: str) -> str:
    """回溯裸 thread_id 的归属用户。"""
    if _table_exists(con, "chat_sessions"):
        row = con.execute(
            "SELECT user_id FROM chat_sessions WHERE thread_id = ? LIMIT 1",
            (thread_id,),
        ).fetchone()
        if row is not None:
            return str(row["user_id"])
    if _table_exists(con, "session_messages"):
        row = con.execute(
            "SELECT user_id FROM session_messages WHERE thread_id = ? "
            "ORDER BY id DESC LIMIT 1",
            (thread_id,),
        ).fetchone()
        if row is not None:
            return str(row["user_id"])
    return LEGACY_USER_ID


def build_plan(con: sqlite3.Connection) -> dict[str, str]:
    """生成「旧键 -> 新键」映射（只包含需要改写的裸键）。"""
    if not _table_exists(con, "checkpoints"):
        return {}
    mapping: dict[str, str] = {}
    for row in con.execute("SELECT DISTINCT thread_id FROM checkpoints"):
        thread_id = str(row["thread_id"])
        if "::" in thread_id:
            continue  # 已经是复合键
        owner = _resolve_owner(con, thread_id)
        mapping[thread_id] = scoped_thread_id(owner, thread_id)
    return mapping


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="迁移 checkpoint 用户维度复合键")
    parser.add_argument(
        "--db", default=str(DEFAULT_DB_PATH), help="会话库路径（默认 backend/src/data/sessions.db）"
    )
    parser.add_argument(
        "--apply", action="store_true", help="真正写入；默认只打印迁移计划"
    )
    args = parser.parse_args(argv)

    db_path = Path(args.db)
    if not db_path.exists():
        print(f"会话库不存在，跳过：{db_path}")
        return 0

    con = sqlite3.connect(str(db_path), timeout=10, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=10000")
    try:
        plan = build_plan(con)
        if not plan:
            print("无需迁移：checkpoint 键已全部带用户维度。")
            return 0
        print(f"待迁移的 checkpoint 键 {len(plan)} 个：")
        for old, new in sorted(plan.items()):
            print(f"  {old}  ->  {new}")
        if not args.apply:
            print("\n（dry-run）加 --apply 执行实际迁移。")
            return 0
        con.execute("BEGIN IMMEDIATE")
        try:
            changed = rebind_checkpoint_threads(con, plan)
            con.execute("COMMIT")
            print(f"\n已迁移 {changed} 组键（checkpoints + writes）。")
        except BaseException:
            con.execute("ROLLBACK")
            raise
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
