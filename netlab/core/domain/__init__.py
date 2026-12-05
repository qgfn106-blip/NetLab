"""Domain 层：只描述物理/拓扑/参数/单位，不依赖 Runtime、Compute、UI、HTTP。"""
from __future__ import annotations

from .records import EdgeRecord, NodeRecord

__all__ = ["EdgeRecord", "NodeRecord", "Model", "NodeDesc", "EdgeDesc", "FrozenMapping", "FrozenSequence"]


def __getattr__(name: str):
    if name in {"Model", "NodeDesc", "EdgeDesc", "FrozenMapping", "FrozenSequence"}:
        from .instances import EdgeDesc, FrozenMapping, FrozenSequence, NodeDesc
        from .model import Model

        return {
            "Model": Model, "NodeDesc": NodeDesc, "EdgeDesc": EdgeDesc,
            "FrozenMapping": FrozenMapping, "FrozenSequence": FrozenSequence,
        }[name]
    raise AttributeError(name)
