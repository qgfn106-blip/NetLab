"""兼容层：Runtime 已迁至 netlab.core.runtime.runtime。"""
from __future__ import annotations

from ..runtime.runtime import Runtime, RuntimeSnapshot, SNAPSHOT_FILE_FORMAT, SNAPSHOT_VERSION

__all__ = ["Runtime", "RuntimeSnapshot", "SNAPSHOT_FILE_FORMAT", "SNAPSHOT_VERSION"]
