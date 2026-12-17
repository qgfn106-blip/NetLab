"""P3 数值后端：带部分主元的高斯消元。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .assembly import AssembledSystem


class EquationSolveError(Exception):
    """线性系统奇异或数值不可解。"""


@dataclass(frozen=True)
class SolverResult:
    values: tuple[tuple[str, float], ...]
    method: str = "gaussian_elimination"
    residual: float = 0.0

    def value(self, name: str) -> float:
        for key, value in self.values:
            if key == name:
                return value
        raise KeyError(name)

    def as_dict(self) -> dict[str, float]:
        return dict(self.values)

    def to_dict(self) -> dict[str, Any]:
        return {
            "values": {key: value for key, value in self.values},
            "method": self.method,
            "residual": self.residual,
        }


class GaussianEliminationBackend:
    """小型稠密线性求解器；用于 P3 最小垂直切片的可复现对拍。"""

    name = "gaussian_elimination"

    def __init__(self, singularity_tolerance: float = 1.0e-12) -> None:
        self.singularity_tolerance = float(singularity_tolerance)

    def solve(self, system: AssembledSystem) -> SolverResult:
        size = len(system.variables)
        if len(system.matrix) != size or len(system.rhs) != size:
            raise EquationSolveError(
                f"方程数与变量数不一致：{len(system.matrix)} 行, {size} 列, {len(system.rhs)} rhs"
            )
        matrix = [list(row) + [system.rhs[index]] for index, row in enumerate(system.matrix)]
        scale = max(
            [1.0]
            + [abs(value) for row in system.matrix for value in row]
            + [abs(value) for value in system.rhs]
        )
        tolerance = self.singularity_tolerance * scale
        for column in range(size):
            pivot = max(range(column, size), key=lambda row: abs(matrix[row][column]))
            if abs(matrix[pivot][column]) <= tolerance:
                raise EquationSolveError(
                    f"矩阵奇异或病态：第 {column} 列主元为 {matrix[pivot][column]!r}"
                )
            if pivot != column:
                matrix[column], matrix[pivot] = matrix[pivot], matrix[column]
            pivot_value = matrix[column][column]
            for row in range(column + 1, size):
                factor = matrix[row][column] / pivot_value
                if factor == 0.0:
                    continue
                matrix[row][column] = 0.0
                for inner in range(column + 1, size + 1):
                    matrix[row][inner] -= factor * matrix[column][inner]
        solution = [0.0] * size
        for row in range(size - 1, -1, -1):
            total = matrix[row][size]
            for column in range(row + 1, size):
                total -= matrix[row][column] * solution[column]
            solution[row] = total / matrix[row][row]
        residual = 0.0
        for row in range(size):
            lhs = sum(system.matrix[row][column] * solution[column] for column in range(size))
            residual = max(residual, abs(lhs - system.rhs[row]))
        return SolverResult(
            values=tuple(zip(system.variables, solution)),
            method=self.name,
            residual=residual,
        )


class SparseLUBackend:
    """基于 LinearSystemSolver 的稀疏 LU 数值后端；稀疏结构来自结构分析。"""

    name = "sparse_lu"

    def __init__(self, singularity_tolerance: float = 1.0e-12) -> None:
        self.singularity_tolerance = float(singularity_tolerance)

    def solve(self, system: AssembledSystem) -> SolverResult:
        import numpy as np

        from ...compute.numerics.linear import LinearSystemSolver

        size = len(system.variables)
        if len(system.matrix) != size or len(system.rhs) != size:
            raise EquationSolveError(
                f"方程数与变量数不一致：{len(system.matrix)} 行, {size} 列, {len(system.rhs)} rhs"
            )
        try:
            from scipy import sparse

            matrix = sparse.csr_matrix(np.asarray(system.matrix, dtype=float))
            solver = LinearSystemSolver(
                scaling=True,
                pivot_tol=self.singularity_tolerance,
                what="方程系统",
            )
            solution = solver.solve(matrix, np.asarray(system.rhs, dtype=float), sparse=True)
        except Exception as exc:  # pragma: no cover - 依赖 scipy 的路径
            raise EquationSolveError(str(exc)) from exc
        residual = 0.0
        for row in range(size):
            lhs = sum(system.matrix[row][column] * float(solution[column]) for column in range(size))
            residual = max(residual, abs(lhs - system.rhs[row]))
        return SolverResult(
            values=tuple((name, float(value)) for name, value in zip(system.variables, solution)),
            method=self.name,
            residual=residual,
        )
