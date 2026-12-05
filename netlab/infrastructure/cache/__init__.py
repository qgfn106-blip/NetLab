"""缓存适配：CompiledModel 进程内缓存，键为稳定编译指纹。"""
from __future__ import annotations

from typing import Any


class CompiledModelCache:
    def __init__(self, capacity: int = 32) -> None:
        self._capacity = max(1, int(capacity))
        self._items: dict[str, Any] = {}

    def get(self, key: str) -> Any | None:
        return self._items.get(key)

    def put(self, key: str, compiled: Any) -> Any:
        if key not in self._items and len(self._items) >= self._capacity:
            oldest = next(iter(self._items))
            self._items.pop(oldest, None)
        self._items[key] = compiled
        return compiled

    def clear(self) -> None:
        self._items.clear()

    def __len__(self) -> int:
        return len(self._items)
