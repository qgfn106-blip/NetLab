"""通用线性方程求解器：行列均衡、稠密 LU / 稀疏 LU 缓存与复数频域求解。

本模块只依赖 NumPy（可选 SciPy），不依赖任何具体物理领域模型或 Scene/Runtime。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

import numpy as np

from ...common.limits import ComputeError
from ..linalg import solve_linear


def load_scipy_linalg() -> tuple[Any, Any]:
    """按需导入 scipy.linalg.(lu_factor, lu_solve)；缺失时返回 (None, None)。"""
    try:
        from scipy.linalg import lu_factor, lu_solve

        return lu_factor, lu_solve
    except Exception:  # pragma: no cover - 依赖可选环境
        return None, None


def load_scipy_sparse() -> tuple[Any, Any]:
    """按需导入 scipy.sparse 与 scipy.sparse.linalg.splu；缺失时返回 (None, None)。"""
    try:
        from scipy import sparse
        from scipy.sparse.linalg import splu

        return sparse, splu
    except Exception:  # pragma: no cover - 依赖可选环境
        return None, None


@dataclass(frozen=True)
class LinearSolveOutput:
    """单次线性求解结果与诊断信息。"""

    solution: np.ndarray
    row_scale: np.ndarray
    col_scale: np.ndarray
    scaled: bool
    reused: bool


class LinearSystemSolver:
    """支持行列均衡、LU 分解缓存（稠密/稀疏）与复数求解的线性后端。"""

    def __init__(
        self,
        *,
        scaling: bool = True,
        pivot_tol: float = 1.0e-14,
        what: str = "线性系统",
        singular_hint: str = "请检查奇异、悬空节点或缺少独立方程",
    ) -> None:
        self.scaling = bool(scaling)
        self.pivot_tol = float(pivot_tol)
        self.what = what
        self.singular_hint = singular_hint

        self._lu_factor_fn, self._lu_solve_fn = load_scipy_linalg()
        self._sparse_mod, self._splu_fn = load_scipy_sparse()

        self._lu_cache: Any = None
        self._lu_matrix: np.ndarray | None = None
        self._lu_col_scale: np.ndarray | None = None
        self._lu_row_scale: np.ndarray | None = None
        self._cached_dt: float | None = None

        self._sparse_lu: Any = None
        self._sparse_key: tuple[Any, ...] | None = None
        self._sparse_col_scale: np.ndarray | None = None

        self.linear_reuse: int = 0
        self.last_scaled: bool = False
        self.last_row_scale: np.ndarray | None = None
        self.last_col_scale: np.ndarray | None = None

    @property
    def sparse_supported(self) -> bool:
        return self._sparse_mod is not None and self._splu_fn is not None

    def invalidate_cache(self) -> None:
        """使稠密/稀疏 LU 缓存失效。"""
        self._lu_cache = None
        self._lu_matrix = None
        self._lu_col_scale = None
        self._lu_row_scale = None
        self._cached_dt = None
        self._sparse_lu = None
        self._sparse_key = None
        self._sparse_col_scale = None

    @staticmethod
    def equilibrate_dense(matrix: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """稠密矩阵行/列最大模均衡。"""
        tiny = 1.0e-300
        absolute = np.abs(matrix)
        row_scale = np.maximum(np.max(absolute, axis=1), tiny)
        row_normalized = absolute / row_scale[:, None]
        col_scale = np.maximum(np.max(row_normalized, axis=0), tiny)
        return row_scale, col_scale

    @staticmethod
    def equilibrate_sparse(csr: Any) -> tuple[np.ndarray, np.ndarray]:
        """稀疏矩阵行/列最大模均衡（不展开成稠密矩阵）。"""
        tiny = 1.0e-300
        abs_csr = abs(csr)
        row_scale = np.asarray(abs_csr.max(axis=1).todense()).ravel()
        row_scale = np.maximum(row_scale, tiny)
        row_norm = abs_csr.multiply(1.0 / row_scale[:, None]).tocsr()
        col_scale = np.asarray(row_norm.max(axis=0).todense()).ravel()
        return row_scale, np.maximum(col_scale, tiny)

    def _format_singular(
        self,
        index: int,
        name_for_index: Callable[[int], str] | None,
    ) -> str:
        target = name_for_index(index) if name_for_index is not None else f"未知量 #{index}"
        return f"{self.what}矩阵奇异（零主元）：{target}；{self.singular_hint}"

    def solve(
        self,
        matrix: Any,
        rhs: np.ndarray,
        *,
        dt: float = 0.0,
        sparse: bool = False,
        scaling: bool | None = None,
        pivot_tol: float | None = None,
        name_for_index: Callable[[int], str] | None = None,
    ) -> np.ndarray:
        """求解实数线性系统 ``A x = b``；矩阵未变时自动复用 LU 分解。"""
        use_scaling = self.scaling if scaling is None else bool(scaling)
        tol = self.pivot_tol if pivot_tol is None else float(pivot_tol)
        if sparse:
            return self._solve_sparse(
                matrix,
                rhs,
                dt=dt,
                scaling=use_scaling,
                pivot_tol=tol,
                name_for_index=name_for_index,
            )
        return self._solve_dense(
            np.asarray(matrix, dtype=float),
            np.asarray(rhs, dtype=float),
            dt=dt,
            scaling=use_scaling,
            pivot_tol=tol,
            name_for_index=name_for_index,
        )

    def _solve_dense(
        self,
        matrix: np.ndarray,
        rhs: np.ndarray,
        *,
        dt: float,
        scaling: bool,
        pivot_tol: float,
        name_for_index: Callable[[int], str] | None,
    ) -> np.ndarray:
        if (
            self._lu_factor_fn is not None
            and self._lu_solve_fn is not None
            and self._lu_cache is not None
            and self._lu_matrix is not None
            and self._lu_col_scale is not None
            and self._lu_row_scale is not None
            and self._cached_dt == dt
            and matrix.shape == self._lu_matrix.shape
            and np.array_equal(matrix, self._lu_matrix)
        ):
            self.linear_reuse += 1
            self.last_scaled = scaling
            self.last_row_scale = self._lu_row_scale
            self.last_col_scale = self._lu_col_scale
            return (
                self._lu_solve_fn(self._lu_cache, rhs / self._lu_row_scale)
                / self._lu_col_scale
            )

        if scaling:
            row_scale, col_scale = self.equilibrate_dense(matrix)
        else:
            row_scale = np.ones(matrix.shape[0])
            col_scale = np.ones(matrix.shape[1])
        self.last_scaled = scaling
        self.last_row_scale = row_scale
        self.last_col_scale = col_scale
        scaled = matrix / row_scale[:, None] / col_scale[None, :]
        scaled_rhs = rhs / row_scale

        if self._lu_factor_fn is not None and self._lu_solve_fn is not None:
            try:
                factor = self._lu_factor_fn(scaled, check_finite=False)
                diagonal = np.abs(np.diag(factor[0]))
                scale = max(
                    1.0e-300,
                    float(np.max(diagonal)) if diagonal.size else 1.0,
                )
                bad = np.where(diagonal <= pivot_tol * scale)[0]
                if bad.size:
                    raise ComputeError(self._format_singular(int(bad[0]), name_for_index))
                z = self._lu_solve_fn(factor, scaled_rhs)
                solution = z / col_scale
                if not np.all(np.isfinite(solution)):
                    raise ComputeError(f"{self.what}求解出现非有限数值")
                self._lu_cache = factor
                self._lu_matrix = matrix.copy()
                self._lu_col_scale = col_scale.copy()
                self._lu_row_scale = row_scale.copy()
                self._cached_dt = dt
                return solution
            except ComputeError:
                raise
            except Exception:
                pass
        return solve_linear(matrix, rhs, what=self.what)

    def _solve_sparse(
        self,
        matrix: Any,
        rhs: np.ndarray,
        *,
        dt: float,
        scaling: bool,
        pivot_tol: float,
        name_for_index: Callable[[int], str] | None,
    ) -> np.ndarray:
        if self._splu_fn is None:  # pragma: no cover - 环境缺少 SciPy
            raise ComputeError("稀疏求解需要 SciPy，请安装 scipy 或把 sparse 设为 off")
        size = int(rhs.shape[0])
        csr = matrix.tocsr()
        csr.sum_duplicates()
        csr.sort_indices()
        if scaling:
            row_scale, col_scale = self.equilibrate_sparse(csr)
        else:
            row_scale = np.ones(size)
            col_scale = np.ones(size)
        self.last_scaled = scaling
        self.last_row_scale = row_scale
        self.last_col_scale = col_scale
        scaled = (
            csr.multiply(1.0 / row_scale[:, None])
            .multiply(1.0 / col_scale[None, :])
            .tocsc()
        )
        scaled_rhs = rhs / row_scale
        key = (
            round(float(dt), 12),
            scaled.nnz,
            scaled.indptr.tobytes(),
            scaled.indices.tobytes(),
            scaled.data.tobytes(),
            row_scale.tobytes(),
            col_scale.tobytes(),
        )
        if self._sparse_lu is not None and self._sparse_key == key:
            self.linear_reuse += 1
            solution = self._sparse_lu.solve(scaled_rhs) / col_scale
            if not np.all(np.isfinite(solution)):
                raise ComputeError(f"{self.what}求解出现非有限数值")
            return solution
        try:
            factor = self._splu_fn(scaled)
        except RuntimeError as exc:
            raise ComputeError(
                f"{self.what}矩阵奇异（稀疏 LU）；{self.singular_hint}"
            ) from exc
        diagonal = np.abs(factor.U.diagonal())
        if diagonal.size:
            scale = max(1.0e-300, float(np.max(diagonal)))
            bad = np.where(diagonal <= pivot_tol * scale)[0]
            if bad.size:
                raise ComputeError(self._format_singular(int(bad[0]), name_for_index))
        solution = factor.solve(scaled_rhs) / col_scale
        if not np.all(np.isfinite(solution)):
            raise ComputeError(f"{self.what}求解出现非有限数值")
        self._sparse_lu = factor
        self._sparse_key = key
        return solution

    def solve_complex(
        self,
        matrix: Any,
        rhs: np.ndarray,
        *,
        sparse: bool = False,
        scaling: bool | None = None,
        pivot_tol: float | None = None,
        name_for_index: Callable[[int], str] | None = None,
    ) -> np.ndarray:
        """求解复数频域线性系统 ``(A + jωE) X = B``。"""
        use_scaling = self.scaling if scaling is None else bool(scaling)
        tol = self.pivot_tol if pivot_tol is None else float(pivot_tol)
        rhs_c = np.asarray(rhs, dtype=complex)
        size = int(rhs_c.shape[0])
        if sparse and self._sparse_mod is not None and self._splu_fn is not None:
            csr = (
                matrix.tocsr().astype(complex)
                if self._sparse_mod.issparse(matrix)
                else self._sparse_mod.csr_matrix(np.asarray(matrix, dtype=complex))
            )
            csr.sum_duplicates()
            csr.sort_indices()
            if use_scaling:
                row_scale, col_scale = self.equilibrate_sparse(csr)
            else:
                row_scale = np.ones(size)
                col_scale = np.ones(size)
            scaled = (
                csr.multiply(1.0 / row_scale[:, None])
                .multiply(1.0 / col_scale[None, :])
                .tocsc()
            )
            try:
                factor = self._splu_fn(scaled)
            except RuntimeError as exc:
                raise ComputeError(
                    f"{self.what}复数矩阵奇异（稀疏 LU）；{self.singular_hint}"
                ) from exc
            diagonal = np.abs(factor.U.diagonal())
            if diagonal.size:
                scale = max(1.0e-300, float(np.max(diagonal)))
                bad = np.where(diagonal <= tol * scale)[0]
                if bad.size:
                    raise ComputeError(self._format_singular(int(bad[0]), name_for_index))
            solution = factor.solve(rhs_c / row_scale) / col_scale
            if not np.all(np.isfinite(solution)):
                raise ComputeError(f"{self.what}复数求解出现非有限数值")
            return solution

        mat_c = (
            matrix.toarray().astype(complex)
            if (self._sparse_mod is not None and self._sparse_mod.issparse(matrix))
            else np.asarray(matrix, dtype=complex)
        )
        if use_scaling:
            row_scale, col_scale = self.equilibrate_dense(mat_c)
            scaled = mat_c / row_scale[:, None] / col_scale[None, :]
            scaled_rhs = rhs_c / row_scale
        else:
            row_scale = np.ones(size)
            col_scale = np.ones(size)
            scaled = mat_c
            scaled_rhs = rhs_c
        try:
            z = np.linalg.solve(scaled, scaled_rhs)
        except np.linalg.LinAlgError as exc:
            raise ComputeError(
                f"{self.what}复数矩阵奇异：{exc}；{self.singular_hint}"
            ) from exc
        solution = z / col_scale
        if not np.all(np.isfinite(solution)):
            raise ComputeError(f"{self.what}复数求解出现非有限数值")
        return solution
