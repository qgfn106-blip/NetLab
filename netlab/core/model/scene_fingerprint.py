"""场景结构指纹：mode + 节点(id,kind) + 边(id,source,target,kind) 的稳定哈希。"""

from __future__ import annotations

import hashlib
from typing import Any


def scene_fingerprint(scene: Any) -> str:
    if scene is None:
        return ""
    parts = [f"mode={getattr(scene, 'mode', '')}"]
    nodes = getattr(scene, "nodes", {}) or {}
    for nid in sorted(nodes):
        rec = nodes[nid]
        parts.append(f"n:{nid}:{getattr(rec, 'kind', '')}")
    edges = getattr(scene, "edges", {}) or {}
    for eid in sorted(edges):
        rec = edges[eid]
        parts.append(
            "e:%s:%s->%s:%s"
            % (eid, getattr(rec, "source", ""), getattr(rec, "target", ""), getattr(rec, "kind", ""))
        )
    return hashlib.sha1("\n".join(parts).encode("utf-8")).hexdigest()
