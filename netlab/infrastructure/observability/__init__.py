"""可观测性适配：轻量计数器与耗时上下文。"""
from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Iterator

class _CounterStore:
    values: dict[str, int] = {}


def increment(name: str, value: int = 1) -> None:
    store = _CounterStore.values
    store[name] = store.get(name, 0) + int(value)


def counters() -> dict[str, int]:
    return dict(_CounterStore.values)


@contextmanager
def timed(name: str) -> Iterator[None]:
    start = time.perf_counter()
    try:
        yield
    finally:
        increment(name + ".count")
        increment(name + ".micros", int((time.perf_counter() - start) * 1_000_000))
