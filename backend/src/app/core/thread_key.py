"""线程键的用户维度编解码。

checkpoint / writes 两张表由 LangGraph 的 SqliteSaver 管理，只有 `thread_id`
一个键，没有用户维度。若直接用前端生成的 `thread_id` 当键，不同用户只要
thread_id 相同就会读到彼此的会话正文。

因此 checkpoint 层的真实键是「用户 + 会话」的复合键：

    scoped_thread_id(user_id, thread_id) -> "用户ID::会话ID"

- 用户 id 恒为 UUID（不含 "::"），所以按第一个 "::" 拆分即可还原会话 id；
- 复合键让越权在**存储层**就不可能：用户 B 即便知道用户 A 的 thread_id，
  写到的也是 "B::thread_id"，与 "A::thread_id" 是两条互不相干的记录；
- 业务表（chat_sessions / session_messages / thread_summaries）保留原始
  thread_id 作为主键，用户维度由各自的 user_id 列承担。

历史数据不符合新模型时用一次性迁移脚本改写（scripts/migrate_user_scope.py），
不在读取路径上保留兼容分支。
"""

from __future__ import annotations

# 用户 id 与会话 id 之间的分隔符；用户 id 是 UUID，不会包含该分隔符。
SCOPE_SEPARATOR = "::"


def scoped_thread_id(user_id: str, thread_id: str) -> str:
    """把用户与会话组合成 checkpoint 层的唯一键。"""
    return f"{user_id}{SCOPE_SEPARATOR}{thread_id}"


def scope_prefix(user_id: str) -> str:
    """某用户所有 checkpoint 键的前缀，用于按用户检索。"""
    return f"{user_id}{SCOPE_SEPARATOR}"


def unscoped_thread_id(scoped: str) -> str:
    """从复合键还原原始会话 id；不是复合键时原样返回。

    按**第一个**分隔符拆分，用户 id 本身不含分隔符，因此后续分隔符
    （若会话 id 允许包含）不会造成误拆。
    """
    head, sep, tail = scoped.partition(SCOPE_SEPARATOR)
    if not sep:
        return scoped
    return tail


def is_scoped(scoped: str) -> bool:
    """判断是否已是复合键。"""
    return SCOPE_SEPARATOR in scoped


__all__ = [
    "SCOPE_SEPARATOR",
    "is_scoped",
    "scope_prefix",
    "scoped_thread_id",
    "unscoped_thread_id",
]
