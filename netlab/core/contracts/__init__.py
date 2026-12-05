"""跨层稳定契约：只含 Protocol / dataclass / 类型别名，不依赖任何实现。"""
from __future__ import annotations

from .compute import ComputeBackend, ComputeSpecLike
from .compiler import CompiledModelLike, ModelCompilerLike
from .model import EdgeLike, ModelLike, NodeLike
from .runtime import RuntimeLike
from .solver import LinearSolverLike, NonlinearSolverLike, TimeIntegratorLike

__all__ = [
    "ComputeBackend", "ComputeSpecLike", "CompiledModelLike", "ModelCompilerLike",
    "EdgeLike", "ModelLike", "NodeLike", "RuntimeLike",
    "LinearSolverLike", "NonlinearSolverLike", "TimeIntegratorLike",
]
