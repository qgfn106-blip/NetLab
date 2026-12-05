"""兼容层：记录类型已迁至 netlab.core.domain.records。"""
from __future__ import annotations

from ..domain.records import EdgeRecord, NodeRecord

__all__ = ["EdgeRecord", "NodeRecord"]
