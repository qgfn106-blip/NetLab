"""数值积分方法归一化、DAE 导数离散规则与电路伴随模型公式。

这些纯函数同时供：
- DaeIntegrator（Equation IR 通用 DAE 求解路径）
- Equation provider（线性方程切片兼容装配）
- CircuitElement（遗留 MNA 伴随模型）
共同使用，保证不同执行路径使用同一套积分公式。
"""

from __future__ import annotations

import math

DEFAULT_INTEGRATION = "trapezoidal"

_INTEGRATION_ALIASES: tuple[tuple[str, str], ...] = (
    ("be", "backward_euler"),
    ("backward-euler", "backward_euler"),
    ("trap", "trapezoidal"),
    ("bdf2", "gear2"),
    ("gear-2", "gear2"),
)


def normalize_integration(value: str | None, default: str = DEFAULT_INTEGRATION) -> str:
    """统一下层使用的积分方法名；未知名称原样返回，交由调用方诊断。"""
    name = str(value or default).strip().lower()
    for alias, canonical in _INTEGRATION_ALIASES:
        if name == alias:
            return canonical
    return name


def dae_derivative_rule(
    dt: float,
    method: str,
    x_prev: float,
    xdot_prev: float | None = None,
    x_prev2: float | None = None,
    *,
    has_history: bool = False,
    same_dt: bool = True,
) -> tuple[float, float]:
    """返回一般 DAE 时间离散系数 ``(alpha, beta)``，使 ``x_dot(t_n) ≈ alpha * x_n + beta``。

    - ``backward_euler``: ``alpha = 1/dt``, ``beta = -x_prev / dt``
    - ``trapezoidal``（已有上一步导数历史时）:
      ``alpha = 2/dt``, ``beta = -2*x_prev/dt - xdot_prev``
    - ``gear2``（已有两步历史且步长未变时）:
      ``alpha = 1.5/dt``, ``beta = (-2*x_prev + 0.5*x_prev2)/dt``
    """
    if not math.isfinite(dt) or dt <= 0.0:
        return 0.0, 0.0
    if method == "trapezoidal" and has_history and xdot_prev is not None:
        alpha = 2.0 / dt
        return alpha, -alpha * x_prev - float(xdot_prev)
    if method == "gear2" and has_history and same_dt and x_prev2 is not None:
        alpha = 1.5 / dt
        return alpha, (-2.0 * x_prev + 0.5 * float(x_prev2)) / dt
    alpha = 1.0 / dt
    return alpha, -alpha * x_prev


def capacitor_companion(
    capacitance: float,
    dt: float,
    method: str,
    history: int,
    v_prev: float,
    i_prev: float | None,
    v_prev2: float | None,
    *,
    same_dt: bool = True,
) -> tuple[float, float]:
    """返回电容伴随模型的 ``(电导, 等效电流源 RHS)``，满足 ``i = G*v - RHS``。"""
    xdot_prev = (
        (float(i_prev) / capacitance)
        if (i_prev is not None and capacitance > 0.0)
        else (0.0 if i_prev is not None else None)
    )
    alpha, beta = dae_derivative_rule(
        dt,
        method,
        v_prev,
        xdot_prev,
        v_prev2,
        has_history=history >= 1,
        same_dt=same_dt,
    )
    conductance = capacitance * alpha
    return conductance, -capacitance * beta


def inductor_companion(
    inductance: float,
    dt: float,
    method: str,
    history: int,
    v_prev: float | None,
    i_prev: float,
    i_prev2: float | None,
    *,
    same_dt: bool = True,
) -> tuple[float, float]:
    """返回电感伴随模型的 ``(系数, RHS)``；方程形式为 ``v_s - v_t - coeff*i = rhs``。"""
    xdot_prev = (
        (float(v_prev) / inductance)
        if (v_prev is not None and inductance > 0.0)
        else (0.0 if v_prev is not None else None)
    )
    alpha, beta = dae_derivative_rule(
        dt,
        method,
        i_prev,
        xdot_prev if i_prev is not None else None,
        i_prev2,
        has_history=history >= 1,
        same_dt=same_dt,
    )
    coefficient = inductance * alpha
    return coefficient, inductance * beta


def inductor_conductance_companion(
    inductance: float,
    dt: float,
    method: str,
    history: int,
    v_prev: float | None,
    i_prev: float,
    i_prev2: float | None,
    *,
    same_dt: bool = True,
) -> tuple[float, float]:
    """返回遗留 MNA 电感电导形式 ``(G, source_current)``，满足 ``i = G*v + source_current``。"""
    coeff, rhs = inductor_companion(
        inductance,
        dt,
        method,
        history,
        v_prev,
        i_prev,
        i_prev2,
        same_dt=same_dt,
    )
    conductance = 1.0 / coeff if coeff != 0.0 else 0.0
    source_current = -rhs * conductance
    return conductance, source_current
