"""物理无关的通用数值求解核：线性求解（稠密/稀疏/复数）与非线性求解（Newton/同伦）。"""

from __future__ import annotations

from .linear import LinearSystemSolver, load_scipy_linalg, load_scipy_sparse
from .nonlinear import (
    NonlinearOptions,
    NonlinearProblem,
    NonlinearSolveResult,
    NonlinearSolver,
    scale_free_residual,
)

__all__ = [
    "LinearSystemSolver",
    "NonlinearOptions",
    "NonlinearProblem",
    "NonlinearSolveResult",
    "NonlinearSolver",
    "load_scipy_linalg",
    "load_scipy_sparse",
    "scale_free_residual",
]
