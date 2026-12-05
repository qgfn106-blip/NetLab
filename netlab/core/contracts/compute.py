"""Compute Backend 契约：统一初始化/步进/求解/诊断/释放生命周期。"""
from __future__ import annotations

from typing import Any, Mapping, Protocol, runtime_checkable


@runtime_checkable
class ComputeSpecLike(Protocol):
    kind: str
    params: Mapping[str, Any]


@runtime_checkable
class ComputeBackend(Protocol):
    name: str

    def initialize(self, compiled: Any) -> None: ...
    def step(self, dt: float) -> Mapping[str, Any]: ...
    def solve(self) -> Mapping[str, Any]: ...
    def diagnostics(self) -> Mapping[str, Any]: ...
    def dispose(self) -> None: ...
