"""残差系统：把 ``ResidualEquation`` 的 AST 求值/稀疏 AD 结果包装为运行期可求值对象。

本模块只做 Python 级残差与稀疏偏导求值（返回三元组列表），不依赖 NumPy/SciPy。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Callable, Mapping, Sequence

from .expr import (
    Binary,
    Compare,
    Const,
    DotVarRef,
    EvalEnvironment,
    Expr,
    FunctionCall,
    InputRef,
    ParamRef,
    Piecewise,
    TimeRef,
    Unary,
    VarRef,
    WaveformRef,
)
from .ir import ResidualEquation


@dataclass(frozen=True)
class ResidualDependency:
    name: str
    variables: tuple[str, ...] = ()
    dots: tuple[str, ...] = ()
    inputs: tuple[str, ...] = ()
    uses_time: bool = False


@dataclass(frozen=True)
class ResidualEvaluation:
    residuals: tuple[float, ...]
    jacobian_x: tuple[tuple[tuple[int, float], ...], ...]
    jacobian_dot: tuple[tuple[tuple[int, float], ...], ...]
    jacobian_u: tuple[tuple[tuple[str, float], ...], ...]


def _depends_on_unknown(expr: Expr) -> bool:
    keys = expr.dependencies()
    return any(key.startswith(("x:", "d:")) or key.startswith("u:") for key in keys)


def is_nonlinear_expr(expr: Expr) -> bool:
    """判断表达式对未知量是否非线性（保守判定，用于选择 Newton/线搜索路径）。"""
    if isinstance(expr, (Const, VarRef, DotVarRef, ParamRef, TimeRef, InputRef, WaveformRef)):
        return False
    if isinstance(expr, Unary):
        if expr.op == "neg":
            return is_nonlinear_expr(expr.arg)
        return True
    if isinstance(expr, Binary):
        if expr.op in {"add", "sub"}:
            return is_nonlinear_expr(expr.left) or is_nonlinear_expr(expr.right)
        if expr.op == "mul":
            left_dep = _depends_on_unknown(expr.left)
            right_dep = _depends_on_unknown(expr.right)
            if not left_dep and not right_dep:
                return False
            if left_dep and right_dep:
                return True
            return is_nonlinear_expr(expr.left) or is_nonlinear_expr(expr.right)
        if expr.op == "div":
            if not _depends_on_unknown(expr.right):
                return is_nonlinear_expr(expr.left)
            return True
        return True
    if isinstance(expr, (Compare, Piecewise, FunctionCall)):
        return True
    return True


def _depends_on_unknown_expr(expr: Expr) -> bool:
    return _depends_on_unknown(expr)


@dataclass(frozen=True)
class ResidualSystem:
    """不可变残差系统，可按任意 ``(x, xdot, u, p, t)`` 求值与求偏导。"""

    variables: tuple[str, ...]
    residuals: tuple[ResidualEquation, ...]
    initial_values: tuple[tuple[str, float], ...] = ()
    _index: Mapping[str, int] = field(init=False, repr=False, compare=False)
    dependencies: tuple[ResidualDependency, ...] = field(
        init=False, repr=False, compare=False
    )
    input_names: tuple[str, ...] = field(init=False, repr=False, compare=False)
    dot_variables: tuple[str, ...] = field(init=False, repr=False, compare=False)
    is_nonlinear: bool = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        variables = tuple(str(name) for name in self.variables)
        if len(set(variables)) != len(variables):
            raise ValueError("残差系统变量名重复")
        object.__setattr__(self, "variables", variables)
        object.__setattr__(self, "residuals", tuple(self.residuals))
        index = {name: idx for idx, name in enumerate(variables)}
        object.__setattr__(self, "_index", MappingProxyType(index))
        dependencies: list[ResidualDependency] = []
        inputs: list[str] = []
        dot_vars: list[str] = []
        nonlinear = False
        for residual in self.residuals:
            deps = residual.expr.dependencies()
            x_names: list[str] = []
            d_names: list[str] = []
            u_names: list[str] = []
            uses_time = False
            for key in deps:
                prefix, _, name = key.partition(":")
                if prefix == "x":
                    x_names.append(name)
                    if name not in index:
                        raise ValueError(
                            f"残差方程 {residual.name!r} 引用了未声明变量 {name!r}"
                        )
                elif prefix == "d":
                    d_names.append(name)
                    if name not in index:
                        raise ValueError(
                            f"残差方程 {residual.name!r} 引用了未声明导数变量 {name!r}"
                        )
                    if name not in dot_vars:
                        dot_vars.append(name)
                elif prefix == "u":
                    u_names.append(name)
                    if name not in inputs:
                        inputs.append(name)
            uses_time = _uses_time(residual.expr)
            if not nonlinear and is_nonlinear_expr(residual.expr):
                nonlinear = True
            dependencies.append(
                ResidualDependency(
                    name=residual.name,
                    variables=tuple(sorted(x_names, key=index.get)),
                    dots=tuple(sorted(d_names, key=index.get)),
                    inputs=tuple(sorted(u_names)),
                    uses_time=uses_time,
                )
            )
        object.__setattr__(self, "dependencies", tuple(dependencies))
        object.__setattr__(self, "input_names", tuple(inputs))
        object.__setattr__(self, "dot_variables", tuple(dot_vars))
        object.__setattr__(self, "is_nonlinear", bool(nonlinear))

    @property
    def size(self) -> int:
        return len(self.residuals)

    def index_of(self, name: str) -> int:
        return self._index[name]

    def initial_state(self) -> dict[str, float]:
        return {name: float(value) for name, value in self.initial_values}

    def evaluate(
        self,
        x: Sequence[float] | Mapping[str, float],
        dots: Mapping[str, float] | None = None,
        *,
        time: float = 0.0,
        inputs: Mapping[str, float] | None = None,
        params: Mapping[str, float] | None = None,
        waveform: Callable[[Mapping[str, Any], float], float] | None = None,
        source_scale: float = 1.0,
    ) -> ResidualEvaluation:
        variables: Mapping[str, float]
        if isinstance(x, Mapping):
            variables = {name: float(x.get(name, 0.0)) for name in self.variables}
        else:
            variables = {
                name: float(x[idx]) for idx, name in enumerate(self.variables)
            }
        env = EvalEnvironment(
            variables=variables,
            dots=dots or {},
            params=params or {},
            time=float(time),
            inputs=inputs or {},
            waveform=waveform,
            source_scale=float(source_scale),
        )
        index = self._index
        values: list[float] = []
        jac_x: list[tuple[tuple[int, float], ...]] = []
        jac_dot: list[tuple[tuple[int, float], ...]] = []
        jac_u: list[tuple[tuple[str, float], ...]] = []
        for residual in self.residuals:
            value, gradient = residual.expr.forward(env)
            values.append(float(value))
            row_x: dict[int, float] = {}
            row_d: dict[int, float] = {}
            row_u: dict[str, float] = {}
            for key, partial in gradient.items():
                if partial == 0.0:
                    continue
                prefix, _, name = key.partition(":")
                if prefix == "x":
                    col = index[name]
                    row_x[col] = row_x.get(col, 0.0) + partial
                elif prefix == "d":
                    col = index[name]
                    row_d[col] = row_d.get(col, 0.0) + partial
                else:
                    row_u[name] = row_u.get(name, 0.0) + partial
            jac_x.append(tuple(sorted(row_x.items())))
            jac_dot.append(tuple(sorted(row_d.items())))
            jac_u.append(tuple(sorted(row_u.items())))
        return ResidualEvaluation(
            residuals=tuple(values),
            jacobian_x=tuple(jac_x),
            jacobian_dot=tuple(jac_dot),
            jacobian_u=tuple(jac_u),
        )


def _uses_time(expr: Expr) -> bool:
    if isinstance(expr, TimeRef):
        return True
    if isinstance(expr, WaveformRef):
        return True
    if isinstance(expr, Unary):
        return _uses_time(expr.arg)
    if isinstance(expr, Binary):
        return _uses_time(expr.left) or _uses_time(expr.right)
    if isinstance(expr, Compare):
        return _uses_time(expr.left) or _uses_time(expr.right)
    if isinstance(expr, Piecewise):
        return _uses_time(expr.otherwise) or any(
            _uses_time(cond) or _uses_time(val) for cond, val in expr.branches
        )
    if isinstance(expr, FunctionCall):
        return any(_uses_time(arg) for arg in expr.args)
    return False


def residual_system_from_program(program: Any) -> ResidualSystem:
    """把 ``EquationProgram`` 转为残差系统。

    线性 ``equations`` 先转为残差；``residuals`` 中与线性方程同名的条目是
    附加非线性贡献，按名称相加合并，保持每个方程/变量一一对应。
    """
    from .expr import add

    residuals: list[ResidualEquation] = []
    positions: dict[str, int] = {}
    for equation in getattr(program, "equations", ()):
        residual = equation.to_residual()
        positions[residual.name] = len(residuals)
        residuals.append(residual)
    for residual in getattr(program, "residuals", ()):
        existing = positions.get(residual.name)
        if existing is None:
            positions[residual.name] = len(residuals)
            residuals.append(residual)
            continue
        previous = residuals[existing]
        residuals[existing] = ResidualEquation(
            name=previous.name,
            expr=add(previous.expr, residual.expr),
            kind=previous.kind,
            component=previous.component,
        )
    return ResidualSystem(
        variables=getattr(program, "variable_names", ()),
        residuals=tuple(residuals),
        initial_values=getattr(program, "initial_values", ()),
    )
