"""数值积分方法归一化与电路伴随模型公式。

这些纯函数同时供 Equation provider（装配方程）和 EquationComputeBackend
（每步回写状态）使用，确保两种执行路径不会各自实现一套积分公式。
"""

from __future__ import annotations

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


def capacitor_companion(
    capacitance: float,
    dt: float,
    method: str,
    history: int,
    v_prev: float,
    i_prev: float | None,
    v_prev2: float | None,
) -> tuple[float, float]:
    """返回电容伴随模型的 (电导, 等效电流源 RHS)。

    BE:    i = C/dt * (v - v_prev)
    梯形:  i = 2C/dt * (v - v_prev) - i_prev
    Gear2: i = C/dt * (1.5v - 2v_prev + 0.5v_prev2)
    """
    if method == "trapezoidal" and history >= 1 and i_prev is not None:
        conductance = 2.0 * capacitance / dt
        return conductance, conductance * v_prev + i_prev
    if method == "gear2" and history >= 1 and v_prev2 is not None:
        conductance = 1.5 * capacitance / dt
        return conductance, conductance * ((4.0 / 3.0) * v_prev - (1.0 / 3.0) * v_prev2)
    conductance = capacitance / dt
    return conductance, conductance * v_prev


def inductor_companion(
    inductance: float,
    dt: float,
    method: str,
    history: int,
    v_prev: float | None,
    i_prev: float,
    i_prev2: float | None,
) -> tuple[float, float]:
    """返回电感伴随模型的 (系数, RHS)；方程形式为 v_s - v_t - coeff*i = rhs。

    BE:    coeff = L/dt,    rhs = -coeff * i_prev
    梯形:  coeff = 2L/dt,   rhs = -v_prev - coeff * i_prev
    Gear2: coeff = 1.5L/dt, rhs = -coeff * ((4/3)i_prev - (1/3)i_prev2)
    """
    if method == "trapezoidal" and history >= 1 and i_prev is not None:
        coefficient = 2.0 * inductance / dt
        return coefficient, -float(v_prev or 0.0) - coefficient * i_prev
    if method == "gear2" and history >= 1 and i_prev2 is not None:
        coefficient = 1.5 * inductance / dt
        return coefficient, -coefficient * (
            (4.0 / 3.0) * i_prev - (1.0 / 3.0) * i_prev2
        )
    coefficient = inductance / dt
    return coefficient, -coefficient * i_prev
