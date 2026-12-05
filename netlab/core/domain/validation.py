"""Domain 校验：编译前发现重复 ID、非法端点与缺失组件。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence


@dataclass(frozen=True)
class Diagnostic:
    code: str
    message: str
    entity_id: str = ""

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message, "entity_id": self.entity_id}


def validate_topology(
    nodes: Sequence[Mapping[str, Any]],
    edges: Sequence[Mapping[str, Any]],
    *,
    known_kinds: Mapping[str, Any] | None = None,
) -> tuple[Diagnostic, ...]:
    diagnostics: list[Diagnostic] = []
    seen: set[str] = set()
    node_ids: set[str] = set()
    for node in nodes:
        ident = str(node.get("id", ""))
        if not ident:
            diagnostics.append(Diagnostic("missing_id", "节点缺少 id"))
            continue
        if ident in seen:
            diagnostics.append(Diagnostic("duplicate_id", "重复 ID: " + ident, ident))
        seen.add(ident)
        node_ids.add(ident)
        kind = str(node.get("kind", ""))
        if known_kinds is not None and kind not in known_kinds:
            diagnostics.append(Diagnostic("unknown_component", "未知组件: " + kind, ident))
    for edge in edges:
        ident = str(edge.get("id", ""))
        if ident in seen:
            diagnostics.append(Diagnostic("duplicate_id", "重复 ID: " + ident, ident))
        seen.add(ident)
        source = str(edge.get("source", ""))
        target = str(edge.get("target", ""))
        if source not in node_ids:
            diagnostics.append(Diagnostic("missing_endpoint", "边 " + ident + " 的起点不存在: " + source, ident))
        if target not in node_ids:
            diagnostics.append(Diagnostic("missing_endpoint", "边 " + ident + " 的终点不存在: " + target, ident))
    return tuple(diagnostics)
