"""拓扑算法：唯一 ID 校验、邻接表与拓扑排序（纯函数）。"""
from __future__ import annotations

from collections import deque
from typing import Any, Iterable, Mapping, Sequence


class TopologyError(ValueError):
    """拓扑非法（重复 ID、悬空端点、环）。"""


def unique_ids(nodes: Iterable[Mapping[str, Any]], edges: Iterable[Mapping[str, Any]]) -> None:
    seen: set[str] = set()
    for item in list(nodes) + list(edges):
        ident = str(item.get("id", ""))
        if not ident:
            raise TopologyError("拓扑元素缺少 id")
        if ident in seen:
            raise TopologyError("重复 ID: " + ident)
        seen.add(ident)


def build_adjacency(edges: Iterable[Mapping[str, Any]]) -> dict[str, list[str]]:
    adjacency: dict[str, list[str]] = {}
    for edge in edges:
        source = str(edge.get("source", ""))
        target = str(edge.get("target", ""))
        adjacency.setdefault(source, []).append(target)
        adjacency.setdefault(target, [])
    return adjacency


def topological_order(node_ids: Sequence[str], edges: Iterable[Mapping[str, Any]]) -> tuple[str, ...]:
    adjacency: dict[str, list[str]] = {str(n): [] for n in node_ids}
    indegree: dict[str, int] = {str(n): 0 for n in node_ids}
    for edge in edges:
        source = str(edge.get("source", ""))
        target = str(edge.get("target", ""))
        if source not in adjacency or target not in adjacency:
            continue
        adjacency[source].append(target)
        indegree[target] += 1
    queue = deque(sorted(n for n, d in indegree.items() if d == 0))
    order: list[str] = []
    while queue:
        current = queue.popleft()
        order.append(current)
        for neighbour in sorted(adjacency[current]):
            indegree[neighbour] -= 1
            if indegree[neighbour] == 0:
                queue.append(neighbour)
    if len(order) != len(indegree):
        raise TopologyError("拓扑存在有向环")
    return tuple(order)
