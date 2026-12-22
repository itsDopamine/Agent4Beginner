"""进程内 TTL + LRU 缓存（线程安全），供检索结果与模型列表复用。"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Hashable
from typing import Any


class TTLCache:
    """带过期时间与容量上限的线程安全缓存。

    读写都在锁内完成；调用方如需防止缓存值被修改，应在存取时自行做深拷贝。
    """

    def __init__(
        self,
        *,
        maxsize: int = 256,
        ttl: float = 1800.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.maxsize = max(0, int(maxsize))
        self.ttl = max(0.0, float(ttl))
        self._clock = clock or time.monotonic
        self._data: OrderedDict[Hashable, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()
        self._hits = 0
        self._misses = 0
        self._evictions = 0

    @property
    def enabled(self) -> bool:
        return self.maxsize > 0 and self.ttl > 0

    def get(self, key: Hashable, default: Any = None) -> Any:
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                self._misses += 1
                return default
            expires_at, value = entry
            if expires_at <= self._clock():
                del self._data[key]
                self._misses += 1
                return default
            self._data.move_to_end(key)
            self._hits += 1
            return value

    def set(self, key: Hashable, value: Any) -> None:
        if self.maxsize <= 0 or self.ttl <= 0:
            return
        with self._lock:
            expires_at = self._clock() + self.ttl
            if key in self._data:
                self._data[key] = (expires_at, value)
                self._data.move_to_end(key)
                return
            while len(self._data) >= self.maxsize:
                self._data.popitem(last=False)
                self._evictions += 1
            self._data[key] = (expires_at, value)

    def delete(self, key: Hashable) -> bool:
        with self._lock:
            return self._data.pop(key, None) is not None

    def clear(self, *, reset_stats: bool = False) -> None:
        with self._lock:
            self._data.clear()
            if reset_stats:
                self._hits = 0
                self._misses = 0
                self._evictions = 0

    def stats(self) -> dict[str, Any]:
        with self._lock:
            now = self._clock()
            expired = [
                key for key, (expires_at, _) in self._data.items() if expires_at <= now
            ]
            for key in expired:
                del self._data[key]
            entries = len(self._data)
            hits = self._hits
            misses = self._misses
            evictions = self._evictions
        total = hits + misses
        return {
            "entries": entries,
            "maxsize": self.maxsize,
            "hits": hits,
            "misses": misses,
            "hit_rate": round(hits / total, 4) if total else 0.0,
            "evictions": evictions,
            "ttl": self.ttl,
        }

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)
