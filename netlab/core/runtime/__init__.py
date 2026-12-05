"""Runtime 子系统：唯一运行态权威与独立 RuntimeState。"""
from __future__ import annotations

from .state import RuntimeState


def __getattr__(name: str):
    if name in {"Runtime", "RuntimeSnapshot", "SNAPSHOT_FILE_FORMAT", "SNAPSHOT_VERSION"}:
        from . import runtime

        return getattr(runtime, name)
    raise AttributeError(name)


__all__ = ["RuntimeState", "Runtime", "RuntimeSnapshot", "SNAPSHOT_FILE_FORMAT", "SNAPSHOT_VERSION"]
