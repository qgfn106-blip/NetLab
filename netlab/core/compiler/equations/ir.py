"""P3 Equation IR：变量、方程、约束与诊断的不可变中间表示。

本模块只描述“要求解什么”，不依赖具体求解器、不引用 Scene/Runtime。
所有容器使用 tuple，保证同一模型多次编译得到可比较、可指纹化的结果。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from ...domain.instances import stable_fingerprint
from .expr import Const, Expr


@dataclass(frozen=True)
class Variable:
    """一个求解自由度。"""

    name: str
    kind: str
    unit: str = ""
    owner: str = ""
    description: str = ""

    def __post_init__(self) -> None:
        for field_name in ("name", "kind", "unit", "owner", "description"):
            object.__setattr__(self, field_name, str(getattr(self, field_name)))

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind,
            "unit": self.unit,
            "owner": self.owner,
            "description": self.description,
        }


@dataclass(frozen=True)
class Term:
    """方程中的一个线性项 coefficient * variable。"""

    variable: str
    coefficient: float = 1.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "variable", str(self.variable))
        object.__setattr__(self, "coefficient", float(self.coefficient))

    def to_dict(self) -> dict[str, Any]:
        return {"variable": self.variable, "coefficient": self.coefficient}


@dataclass(frozen=True)
class Equation:
    """形如 sum(coefficient * variable) = rhs 的线性方程。"""

    name: str
    terms: tuple[Term, ...] = ()
    rhs: float = 0.0
    kind: str = "algebraic"
    component: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", str(self.name))
        object.__setattr__(self, "rhs", float(self.rhs))
        object.__setattr__(self, "kind", str(self.kind))
        object.__setattr__(self, "component", str(self.component))
        object.__setattr__(self, "terms", tuple(self.terms))

    def coefficient(self, variable: str) -> float:
        return sum(term.coefficient for term in self.terms if term.variable == variable)

    @property
    def variables(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(term.variable for term in self.terms))

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "terms": [term.to_dict() for term in self.terms],
            "rhs": self.rhs,
            "kind": self.kind,
            "component": self.component,
        }

    def to_residual(self) -> "ResidualEquation":
        """转换为残差形式 ``sum(term) - rhs = 0``。"""
        from .expr import VarRef, add, mul, neg

        parts = [
            mul(Const(term.coefficient), VarRef(term.variable)) for term in self.terms
        ]
        if self.rhs != 0.0:
            parts.append(Const(-self.rhs))
        expr: Expr = add(*parts) if parts else Const(0.0)
        del neg
        return ResidualEquation(
            name=self.name,
            expr=expr,
            kind=self.kind,
            component=self.component,
        )


@dataclass(frozen=True)
class ResidualEquation:
    """形如 ``F_expr(x, xdot, t, u, p) = 0`` 的非线性/DAE 残差方程。"""

    name: str
    expr: Expr
    kind: str = "algebraic"
    component: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", str(self.name))
        object.__setattr__(self, "kind", str(self.kind))
        object.__setattr__(self, "component", str(self.component))

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "expr": self.expr.to_dict(),
            "kind": self.kind,
            "component": self.component,
        }


@dataclass(frozen=True)
class Constraint:
    """变量之间的附加约束（当前最小切片保留结构，MNA 暂不生成）。"""

    name: str
    kind: str
    variables: tuple[str, ...] = ()
    description: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", str(self.name))
        object.__setattr__(self, "kind", str(self.kind))
        object.__setattr__(self, "variables", tuple(str(item) for item in self.variables))
        object.__setattr__(self, "description", str(self.description))

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind,
            "variables": list(self.variables),
            "description": self.description,
        }


@dataclass(frozen=True)
class EquationDiagnostic:
    """可定位到组件/变量/参数的诊断。"""

    code: str
    message: str
    severity: str = "error"
    component: str = ""
    variable: str = ""
    parameter: str = ""
    port: str = ""
    equation: str = ""

    def __post_init__(self) -> None:
        for field_name in (
            "code",
            "message",
            "severity",
            "component",
            "variable",
            "parameter",
            "port",
            "equation",
        ):
            object.__setattr__(self, field_name, str(getattr(self, field_name)))

    @property
    def is_error(self) -> bool:
        return self.severity == "error"

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "severity": self.severity,
            "component": self.component,
            "variable": self.variable,
            "parameter": self.parameter,
            "port": self.port,
            "equation": self.equation,
        }


@dataclass(frozen=True)
class EquationProgram:
    """一次方程编译的结果（尚未装配为矩阵）。"""

    mode: str
    variables: tuple[Variable, ...]
    equations: tuple[Equation, ...]
    constraints: tuple[Constraint, ...] = ()
    diagnostics: tuple[EquationDiagnostic, ...] = ()
    metadata: tuple[tuple[str, Any], ...] = ()
    residuals: tuple[ResidualEquation, ...] = ()
    initial_values: tuple[tuple[str, float], ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "mode", str(self.mode))
        object.__setattr__(self, "variables", tuple(self.variables))
        object.__setattr__(self, "equations", tuple(self.equations))
        object.__setattr__(self, "constraints", tuple(self.constraints))
        object.__setattr__(self, "diagnostics", tuple(self.diagnostics))
        object.__setattr__(self, "metadata", tuple(self.metadata))
        object.__setattr__(self, "residuals", tuple(self.residuals))
        object.__setattr__(
            self,
            "initial_values",
            tuple((str(key), float(value)) for key, value in self.initial_values),
        )

    @property
    def variable_names(self) -> tuple[str, ...]:
        return tuple(variable.name for variable in self.variables)

    @property
    def equation_names(self) -> tuple[str, ...]:
        return tuple(equation.name for equation in self.equations)

    @property
    def residual_names(self) -> tuple[str, ...]:
        return tuple(residual.name for residual in self.residuals)

    def initial_state(self) -> dict[str, float]:
        return dict(self.initial_values)

    @property
    def errors(self) -> tuple[EquationDiagnostic, ...]:
        return tuple(item for item in self.diagnostics if item.is_error)

    def metadata_dict(self) -> dict[str, Any]:
        return dict(self.metadata)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "variables": [variable.to_dict() for variable in self.variables],
            "equations": [equation.to_dict() for equation in self.equations],
            "constraints": [item.to_dict() for item in self.constraints],
            "diagnostics": [item.to_dict() for item in self.diagnostics],
            "metadata": {key: value for key, value in self.metadata},
            "residuals": [item.to_dict() for item in self.residuals],
            "initial_values": [[key, value] for key, value in self.initial_values],
        }

    def fingerprint(self) -> str:
        return stable_fingerprint(self.to_dict())


@dataclass(frozen=True)
class EquationContext:
    """编译期上下文：时间、步长、积分方法与历史状态。"""

    time: float = 0.0
    dt: float | None = None
    state: tuple[tuple[str, float], ...] = ()
    integration: str | None = None
    dae: bool = False
    input_source: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "time", float(self.time))
        if self.dt is not None:
            object.__setattr__(self, "dt", float(self.dt))
        object.__setattr__(
            self,
            "state",
            tuple((str(key), float(value)) for key, value in self.state),
        )
        if self.integration is not None:
            normalized = str(self.integration).strip().lower() or None
            object.__setattr__(self, "integration", normalized)
        object.__setattr__(self, "dae", bool(self.dae))
        object.__setattr__(
            self,
            "input_source",
            None if self.input_source is None else str(self.input_source),
        )

    def state_dict(self) -> dict[str, float]:
        return dict(self.state)

    def fingerprint(self) -> str:
        return stable_fingerprint(
            {
                "time": self.time,
                "dt": self.dt,
                "state": list(self.state),
                "integration": self.integration,
                "dae": self.dae,
                "input_source": self.input_source,
            }
        )


def term_sum(terms: Iterable[Term]) -> dict[str, float]:
    """合并同类项，返回变量名到系数的映射。"""

    merged: dict[str, float] = {}
    for term in terms:
        merged[term.variable] = merged.get(term.variable, 0.0) + term.coefficient
    return merged
