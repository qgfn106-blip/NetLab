"""通用 DAE 时间离散状态机。

把 ``backward_euler`` / ``trapezoidal`` / ``gear2`` 的启动步降阶、步长变化
历史重置和逐变量历史滚动从方程 provider 中抽出，供 ``EquationComputeBackend``
在每个 step 直接注入 ``DotVarRef`` 系数。

设计要点：
- 每个状态变量分别维护 ``x_prev`` / ``x_prev2`` / ``xdot_prev``；
- 第一步（无历史）统一退化为 backward Euler；
- trapezoidal 从第二步起使用上一步的导数历史；
- gear2 需要两步历史且步长未变（步长变化自动清历史）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from .integration import dae_derivative_rule, normalize_integration


@dataclass
class DaeIntegrator:
    """面向 Equation IR 残差求值的时间离散状态机。"""

    method: str = "trapezoidal"
    variable_names: tuple[str, ...] = ()
    _x_prev: dict[str, float] = field(default_factory=dict, repr=False)
    _x_prev2: dict[str, float] = field(default_factory=dict, repr=False)
    _xdot_prev: dict[str, float] = field(default_factory=dict, repr=False)
    _has_history: bool = False
    _steps: int = 0
    _dt_prev: float | None = None

    def __post_init__(self) -> None:
        self.method = normalize_integration(self.method)

    def reset(self, initial_values: Mapping[str, float] | None = None) -> None:
        """以给定初值重新开始积分历史（第一步按 BE 启动）。"""
        initial = dict(initial_values or {})
        self._x_prev = {name: float(initial.get(name, 0.0)) for name in self.variable_names}
        self._x_prev2 = {}
        self._xdot_prev = {}
        self._has_history = False
        self._steps = 0
        self._dt_prev = None

    def set_variables(self, variable_names: tuple[str, ...]) -> None:
        self.variable_names = tuple(variable_names)

    def coefficients(self, dt: float) -> dict[str, tuple[float, float]]:
        """返回每个变量的 ``(alpha, beta)``，使 ``x_dot ≈ alpha * x + beta``。"""
        if not self.variable_names:
            return {}
        same_dt = self._dt_prev is not None and self._dt_prev == dt
        result: dict[str, tuple[float, float]] = {}
        for name in self.variable_names:
            x_prev = self._x_prev.get(name, 0.0)
            alpha, beta = dae_derivative_rule(
                dt,
                self.method,
                x_prev,
                self._xdot_prev.get(name),
                self._x_prev2.get(name),
                has_history=self._has_history,
                same_dt=same_dt,
            )
            result[name] = (alpha, beta)
        return result

    def advance(self, values: Mapping[str, float], dt: float) -> None:
        """接受一次解并滚动历史。"""
        coefficients = self.coefficients(dt)
        new_x = {name: float(values.get(name, 0.0)) for name in self.variable_names}
        xdot: dict[str, float] = {}
        for name in self.variable_names:
            alpha, beta = coefficients.get(name, (0.0, 0.0))
            xdot[name] = alpha * new_x.get(name, 0.0) + beta

        # 启动步结束后上一初值仍是合法的“前两步”历史：gear2 在第二步即可
        # 使用 (x_0, x_1) 两步历史，与 legacy 伴随模型一致。
        self._x_prev2 = dict(self._x_prev)
        self._x_prev = new_x
        self._xdot_prev = xdot
        self._has_history = True
        self._steps += 1
        self._dt_prev = float(dt)

    def capture(self) -> dict[str, Any]:
        """返回可序列化的检查点。"""
        return {
            "method": self.method,
            "variable_names": list(self.variable_names),
            "x_prev": dict(self._x_prev),
            "x_prev2": dict(self._x_prev2),
            "xdot_prev": dict(self._xdot_prev),
            "has_history": self._has_history,
            "steps": self._steps,
            "dt_prev": self._dt_prev,
        }

    def restore(self, payload: Mapping[str, Any]) -> None:
        """从 :meth:`capture` 的检查点恢复。"""
        self.method = normalize_integration(str(payload.get("method", self.method)))
        self.variable_names = tuple(payload.get("variable_names", self.variable_names))
        self._x_prev = {str(k): float(v) for k, v in dict(payload.get("x_prev", {})).items()}
        self._x_prev2 = {str(k): float(v) for k, v in dict(payload.get("x_prev2", {})).items()}
        self._xdot_prev = {
            str(k): float(v) for k, v in dict(payload.get("xdot_prev", {})).items()
        }
        self._has_history = bool(payload.get("has_history", False))
        self._steps = int(payload.get("steps", 0))
        raw_dt = payload.get("dt_prev")
        self._dt_prev = None if raw_dt is None else float(raw_dt)

    def state_values(self) -> dict[str, float]:
        """兼容旧 state_values 的只读映射（当前步的 x，无历史时回退 x_prev）。"""
        return dict(self._x_prev)


__all__ = ["DaeIntegrator"]
