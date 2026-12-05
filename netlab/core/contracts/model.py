"""Model 层的只读结构契约。"""
from __future__ import annotations

from typing import Any, Mapping, Protocol, Sequence, runtime_checkable


@runtime_checkable
class NodeLike(Protocol):
    id: str
    kind: str
    params: Mapping[str, Any]


@runtime_checkable
class EdgeLike(Protocol):
    id: str
    source: str
    target: str
    kind: str
    params: Mapping[str, Any]


@runtime_checkable
class ModelLike(Protocol):
    mode: str
    integration: str
    solve_algebraic: bool
    nodes: Sequence[NodeLike]
    edges: Sequence[EdgeLike]
    fingerprint: str
