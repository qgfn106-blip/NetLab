"""活对象到编译产物的兼容适配层。

只允许出现在兼容边界：把旧 Scene 的当前运行态复制为普通字典，供需要
"从当前状态继续"的旧调用使用。Runtime 与 CompiledModel 不持有 Scene 引用。
"""
from __future__ import annotations

import copy
from typing import Any


def scene_initial_state(scene: Any) -> dict[str, Any]:
    """把活 Scene 的当前运行态复制成普通字典，供 Runtime 重建独立场景。"""
    nodes: dict[str, Any] = {}
    for node_id, record in getattr(scene, "nodes", {}).items():
        nodes[str(node_id)] = {
            "data": copy.deepcopy(getattr(record, "data", {}) or {}),
            "state": copy.deepcopy(getattr(record, "state", {}) or {}),
            "inputs": copy.deepcopy(getattr(record, "inputs", {}) or {}),
        }
    edges: dict[str, Any] = {}
    for edge_id, record in getattr(scene, "edges", {}).items():
        edges[str(edge_id)] = {"state": copy.deepcopy(getattr(record, "state", {}) or {})}
    clock = getattr(scene, "clock", None)
    return {"nodes": nodes, "edges": edges, "time": float(getattr(clock, "time", 0.0) or 0.0)}
