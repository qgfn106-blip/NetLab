"""物理无关的通用非线性方程求解器（Newton-Raphson + 线搜索 + 同伦回退）。

从 CircuitSolver 提取成熟收敛策略，同时服务于残差形式 ``F(x) = 0``（通用方程后端）
与直接不动点印记形式（遗留 MNA），保证两者共用同一套收敛判定、残差尺度与同伦机制。
"""

from __future__ import annotations

import time as _time
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

import numpy as np

from ...common.limits import ComputeError
from .linear import LinearSystemSolver


@dataclass(frozen=True)
class NonlinearOptions:
    """通用非线性求解参数。"""

    max_iter: int = 60
    reltol: float = 1.0e-9
    vntol: float = 1.0e-6
    abstol: float = 1.0e-6
    residual_tol: float = 0.0
    residual_safety_tol: float = 1.0e-8
    gmin: float = 1.0e-3
    gmin_steps: int = 10
    src_steps: int = 10
    scaling: bool = True
    pivot_tol: float = 1.0e-14
    max_abs_value: float = 1.0e9
    line_search_steps: int = 8


@dataclass(frozen=True)
class NonlinearSolveResult:
    """非线性求解输出及收敛诊断。"""

    solution: np.ndarray
    iterations: int
    converged: bool
    residual: float
    worst_index: int | None
    attempted_strategies: tuple[str, ...] = ()
    status: str = "converged"


class NonlinearProblem(Protocol):
    """通用残差问题契约：``F(x) = 0`` 及其 Jacobian ``J(x) = ∂F/∂x``。"""

    size: int

    def evaluate(
        self,
        x: np.ndarray,
        *,
        gmin: float = 0.0,
        source_scale: float = 1.0,
        iteration: int = 0,
    ) -> tuple[np.ndarray, Any]:
        """返回 ``(F(x), J(x))``。"""
        ...


def scale_free_residual(
    jacobian: Any,
    x: np.ndarray,
    residual_vec: np.ndarray,
    *,
    rhs_scale_vec: np.ndarray | None = None,
    dt: float = 1.0,
) -> tuple[float, int | None]:
    """尺度无关的后向残差：``‖F(x)‖∞ / (‖|J||x|‖∞ + dt·‖scale‖∞ + 1e-30)``。"""
    abs_res = np.asarray(np.abs(residual_vec)).ravel()
    if not abs_res.size:
        return 0.0, None
    abs_x = np.abs(np.asarray(x, dtype=float))
    j_scale = float(np.max(np.asarray(abs(jacobian) @ abs_x).ravel()))
    rhs_scale = (
        float(np.max(np.abs(rhs_scale_vec)))
        if rhs_scale_vec is not None and rhs_scale_vec.size
        else float(np.max(abs_res))
    )
    denominator = j_scale + max(0.0, float(dt)) * rhs_scale + 1.0e-30
    worst = int(np.argmax(abs_res))
    return float(abs_res[worst]) / denominator, worst


class NonlinearSolver:
    """通用 Damped Newton-Raphson + Armijo 线搜索 + gmin/source stepping 求解器。"""

    def __init__(
        self,
        linear_solver: LinearSystemSolver | None = None,
        options: NonlinearOptions | None = None,
    ) -> None:
        self.options = options or NonlinearOptions()
        self.linear_solver = linear_solver or LinearSystemSolver(
            scaling=self.options.scaling,
            pivot_tol=self.options.pivot_tol,
        )

    def tolerance_vector(
        self,
        new_x: np.ndarray,
        old_x: np.ndarray,
        *,
        abs_tols: np.ndarray | None = None,
    ) -> np.ndarray:
        if abs_tols is not None:
            base = abs_tols
        else:
            base = np.full(new_x.shape[0], self.options.vntol, dtype=float)
        return base + self.options.reltol * np.maximum(np.abs(new_x), np.abs(old_x))

    def _residual_limit(self) -> float:
        if self.options.residual_tol > 0.0:
            return float(self.options.residual_tol)
        if self.options.residual_safety_tol > 0.0:
            return float(self.options.residual_safety_tol)
        return 0.0

    def _line_search(
        self,
        problem: Any,
        x: np.ndarray,
        step_dx: np.ndarray,
        *,
        current_residual: float,
        gmin: float,
        source_scale: float,
        dt: float,
    ) -> tuple[np.ndarray, float, int | None]:
        base = np.asarray(x, dtype=float)
        if not np.all(np.isfinite(step_dx)):
            return base, current_residual, None
        best: tuple[float, np.ndarray, int | None] | None = None
        alpha = 1.0
        for _ in range(max(1, int(self.options.line_search_steps))):
            candidate = base + alpha * step_dx
            if not np.all(np.isfinite(candidate)):
                alpha *= 0.5
                continue
            if np.max(np.abs(candidate)) > self.options.max_abs_value:
                alpha *= 0.5
                continue
            try:
                f_cand, j_cand = problem.evaluate(
                    candidate,
                    gmin=gmin,
                    source_scale=source_scale,
                    iteration=-1,
                )
                residual, worst = scale_free_residual(j_cand, candidate, f_cand, dt=dt)
            except ComputeError:
                alpha *= 0.5
                continue
            if best is None or residual < best[0]:
                best = (residual, candidate, worst)
            if (
                not np.isfinite(current_residual)
                or current_residual <= 1.0e-15
                or residual <= max(1.0e-15, current_residual * (1.0 - 1.0e-4 * alpha))
            ):
                return candidate, residual, worst
            alpha *= 0.5
        if best is not None:
            return best[1], best[0], best[2]
        return base, current_residual, None

    def _newton_loop(
        self,
        problem: Any,
        initial: np.ndarray,
        *,
        dt: float,
        gmin: float,
        source_scale: float,
        is_nonlinear: bool,
        sparse: bool,
        abs_tols: np.ndarray | None,
        deadline: float | None,
        name_for_index: Callable[[int], str] | None,
        step_limiter: Callable[[np.ndarray, np.ndarray], np.ndarray] | None,
    ) -> tuple[np.ndarray, int, bool, float, int | None]:
        x = np.array(initial, dtype=float, copy=True)
        iterations = 0
        converged = not is_nonlinear
        residual = 0.0
        worst: int | None = None
        max_iter = max(1, int(self.options.max_iter)) if is_nonlinear else 1
        res_limit = self._residual_limit()

        for iteration in range(max_iter):
            if deadline is not None and _time.perf_counter() > deadline:
                raise ComputeError("单步计算超时，已中止 Newton 迭代")
            iterations = iteration + 1
            f_val, jacobian = problem.evaluate(
                x,
                gmin=gmin,
                source_scale=source_scale,
                iteration=iteration,
            )
            if gmin > 0.0:
                diag_limit = getattr(problem, "gmin_diag_count", x.shape[0])
                for idx in range(int(diag_limit)):
                    jacobian[idx, idx] += gmin
                    f_val[idx] += gmin * x[idx]

            dx = self.linear_solver.solve(
                jacobian,
                -f_val,
                dt=dt,
                sparse=sparse,
                scaling=self.options.scaling,
                pivot_tol=self.options.pivot_tol,
                name_for_index=name_for_index,
            )
            if not np.all(np.isfinite(dx)):
                raise ComputeError("非线性求解增量出现非有限数值")
            candidate = x + dx
            if np.max(np.abs(candidate)) > self.options.max_abs_value:
                raise ComputeError("求解变量幅值超过 1e9，仿真已发散")

            if not is_nonlinear:
                f_after, j_after = problem.evaluate(
                    candidate, gmin=gmin, source_scale=source_scale, iteration=iteration
                )
                residual, worst = scale_free_residual(j_after, candidate, f_after, dt=dt)
                if res_limit > 0.0 and residual > res_limit:
                    target = name_for_index(worst) if (worst is not None and name_for_index) else f"#{worst}"
                    raise ComputeError(
                        f"线性系统解质量不足（后向残差 {residual:.3g} > {res_limit:.3g}）："
                        f"最大残差量 {target}"
                    )
                x = candidate
                converged = True
                break

            current_residual, _ = scale_free_residual(jacobian, x, f_val, dt=dt)
            accepted, true_residual, true_worst = self._line_search(
                problem,
                x,
                dx,
                current_residual=current_residual,
                gmin=gmin,
                source_scale=source_scale,
                dt=dt,
            )
            if step_limiter is not None:
                accepted = step_limiter(x, accepted)
            delta = np.abs(accepted - x)
            delta_ok = bool(np.all(delta <= self.tolerance_vector(accepted, x, abs_tols=abs_tols)))
            x = accepted
            residual = true_residual
            worst = true_worst
            residual_ok = True if res_limit <= 0.0 else (residual <= res_limit)
            if iteration > 0 and delta_ok and residual_ok:
                converged = True
                break

        return x, iterations, converged, residual, worst

    def solve(
        self,
        problem: Any,
        initial: np.ndarray,
        *,
        dt: float = 1.0,
        is_nonlinear: bool = True,
        sparse: bool = False,
        abs_tols: np.ndarray | None = None,
        deadline: float | None = None,
        name_for_index: Callable[[int], str] | None = None,
        step_limiter: Callable[[np.ndarray, np.ndarray], np.ndarray] | None = None,
        capture_state: Callable[[], Any] | None = None,
        restore_state: Callable[[Any], None] | None = None,
    ) -> NonlinearSolveResult:
        """执行 Newton + gmin stepping + source stepping 求解。"""
        solution, iterations, converged, residual, worst = self._newton_loop(
            problem,
            initial,
            dt=dt,
            gmin=0.0,
            source_scale=1.0,
            is_nonlinear=is_nonlinear,
            sparse=sparse,
            abs_tols=abs_tols,
            deadline=deadline,
            name_for_index=name_for_index,
            step_limiter=step_limiter,
        )
        attempted: list[str] = []
        if not converged and is_nonlinear and self.options.gmin_steps > 0:
            attempted.append("gmin stepping")
            gmin = max(1.0e-15, float(self.options.gmin))
            for _ in range(max(1, int(self.options.gmin_steps))):
                snap = capture_state() if capture_state else None
                trial, trial_iters, trial_ok, _, _ = self._newton_loop(
                    problem,
                    solution,
                    dt=dt,
                    gmin=gmin,
                    source_scale=1.0,
                    is_nonlinear=True,
                    sparse=sparse,
                    abs_tols=abs_tols,
                    deadline=deadline,
                    name_for_index=name_for_index,
                    step_limiter=step_limiter,
                )
                iterations += trial_iters
                if trial_ok:
                    solution = trial
                elif restore_state and snap is not None:
                    restore_state(snap)
                gmin *= 0.1
            solution, trial_iters, converged, residual, worst = self._newton_loop(
                problem,
                solution,
                dt=dt,
                gmin=0.0,
                source_scale=1.0,
                is_nonlinear=True,
                sparse=sparse,
                abs_tols=abs_tols,
                deadline=deadline,
                name_for_index=name_for_index,
                step_limiter=step_limiter,
            )
            iterations += trial_iters

        if not converged and is_nonlinear and self.options.src_steps > 0:
            attempted.append("source stepping")
            steps = max(1, int(self.options.src_steps))
            for step in range(1, steps + 1):
                scale = step / steps
                snap = capture_state() if capture_state else None
                trial, trial_iters, trial_ok, _, _ = self._newton_loop(
                    problem,
                    solution,
                    dt=dt,
                    gmin=0.0,
                    source_scale=scale,
                    is_nonlinear=True,
                    sparse=sparse,
                    abs_tols=abs_tols,
                    deadline=deadline,
                    name_for_index=name_for_index,
                    step_limiter=step_limiter,
                )
                iterations += trial_iters
                if trial_ok:
                    solution = trial
                else:
                    if restore_state and snap is not None:
                        restore_state(snap)
                    break
            solution, trial_iters, converged, residual, worst = self._newton_loop(
                problem,
                solution,
                dt=dt,
                gmin=0.0,
                source_scale=1.0,
                is_nonlinear=True,
                sparse=sparse,
                abs_tols=abs_tols,
                deadline=deadline,
                name_for_index=name_for_index,
                step_limiter=step_limiter,
            )
            iterations += trial_iters

        return NonlinearSolveResult(
            solution=solution,
            iterations=iterations,
            converged=converged,
            residual=float(residual),
            worst_index=worst,
            attempted_strategies=tuple(attempted),
            status="converged" if converged else "failed",
        )
