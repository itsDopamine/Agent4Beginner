"""进程内滑动窗口限流器（线程安全），供登录、对话流、图片上传共用。

设计取舍：
- 只做**进程内**限流。多进程/多实例部署时每个进程各算一份，实际阈值会被放大；
  公网部署应在网关层再加一层限流（见 AGENTS.md 已知限制）。
- 计数按「主体 + 动作」分桶，主体可以是账号 id、用户 id 或客户端 IP。
- 失败次数型限流（如登录）只统计**失败**，成功登录不消耗额度，避免误伤正常用户。
"""

from __future__ import annotations

import threading
import time
from collections import deque


class SlidingWindowLimiter:
    """按主体统计窗口内事件次数，超阈值即拒绝。"""

    def __init__(self, limit: int, window_seconds: float) -> None:
        self.limit = max(1, int(limit))
        self.window_seconds = max(0.001, float(window_seconds))
        self._buckets: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, now: float) -> None:
        """清理空桶与过期条目，避免字典无限增长。"""
        cutoff = now - self.window_seconds
        for key in [k for k, bucket in self._buckets.items() if not bucket]:
            self._buckets.pop(key, None)
        for bucket in self._buckets.values():
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

    def allow(self, key: str, *, now: float | None = None) -> bool:
        """是否允许该主体再发生一次事件；允许时同时计数。"""
        moment = time.monotonic() if now is None else now
        cutoff = moment - self.window_seconds
        with self._lock:
            self._prune(moment)
            bucket = self._buckets.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.limit:
                return False
            bucket.append(moment)
            return True

    def record_failure(self, key: str, *, now: float | None = None) -> int:
        """记录一次失败并返回窗口内累计失败次数。"""
        moment = time.monotonic() if now is None else now
        cutoff = moment - self.window_seconds
        with self._lock:
            self._prune(moment)
            bucket = self._buckets.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            bucket.append(moment)
            return len(bucket)

    def count(self, key: str, *, now: float | None = None) -> int:
        """查看窗口内已发生的次数（不计数），用于"先判断再执行"的失败锁定。"""
        moment = time.monotonic() if now is None else now
        cutoff = moment - self.window_seconds
        with self._lock:
            self._prune(moment)
            bucket = self._buckets.get(key)
            if not bucket:
                return 0
            return sum(1 for item in bucket if item > cutoff)

    def reset(self, key: str) -> None:
        """清空某个主体的计数（登录成功后调用，避免累积惩罚）。"""
        with self._lock:
            self._buckets.pop(key, None)

    def retry_after(self, key: str, *, now: float | None = None) -> float:
        """返回该主体还需等待多少秒才允许下一次事件（用于 Retry-After）。"""
        moment = time.monotonic() if now is None else now
        with self._lock:
            bucket = self._buckets.get(key)
            if not bucket or len(bucket) < self.limit:
                return 0.0
            oldest = bucket[0]
            return max(0.0, oldest + self.window_seconds - moment)


__all__ = ["SlidingWindowLimiter"]
