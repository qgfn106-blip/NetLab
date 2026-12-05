"""数值求解器契约：专业算法藏在实现内，调用方只依赖接口。"""
from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class LinearSolverLike(Protocol):
    def factorize(self, matrix: Any) -> Any: ...
    def solve(self, rhs: Any) -> Any: ...


@runtime_checkable
class NonlinearSolverLike(Protocol):
    def solve(self, residual: Any, jacobian: Any, initial: Any, **options: Any) -> Any: ...


@runtime_checkable
class TimeIntegratorLike(Protocol):
    name: str

    def step(self, state: Any, derivative: Any, dt: float) -> Any: ...
