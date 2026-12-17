"""组件方程贡献者（Phase 3 Step C1）。

把电路域每个元件种类对本构残差的贡献，从 ``CircuitEquationProvider``
的集中式 if/elif 链中拆出来：每个元件是一种 ``ComponentContributor``，
统一提供 ``declare_variables`` / ``contribute_residuals`` /
``initial_conditions`` / ``describe_capabilities`` 四个接口。

本模块只依赖 Equation IR 的表达式层（``expr``）与 ``ir``，不依赖任何
求解器实现。真正的残差装配与线性化由 Provider/后端完成。

变量命名约定与 Provider 一致：节点电压为 ``V(<node id>)``，支路电流为
``I(<element id>)``，内部结电压为 ``Vj(<element id>)``。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Protocol, Sequence

from .expr import (
    Const,
    DotVarRef,
    Expr,
    FunctionCall,
    InputRef,
    ParamRef,
    TimeRef,
    VarRef,
    WaveformRef,
    add,
    exp,
    log,
    mul,
    neg,
    sub,
    tanh,
)
from .ir import ResidualEquation, Variable


def voltage_name(node_id: str) -> str:
    """节点电压变量名（与 CircuitEquationProvider 的既有命名一致）。"""
    return f"V({node_id})"


def branch_name(edge_id: str) -> str:
    """支路电流变量名。"""
    return f"I({edge_id})"


def _node_voltage(node_id: str) -> Expr:
    return VarRef(voltage_name(node_id))


def _value_param(element: Any, *names: str, default: float = 0.0) -> float:
    params = getattr(element, "params", None) or {}
    for name in names:
        try:
            value = params.get(name)
        except AttributeError:
            value = None
        if value is not None:
            try:
                return float(value)
            except (TypeError, ValueError):
                continue
    return float(default)


def _source_expr(
    element: Any,
    *names: str,
    default: float = 0.0,
    context: "ContributionContext | None" = None,
) -> Expr:
    """独立源激励表达式：带 ``wave`` 参数时延迟到求值期按时间计算。"""
    if context is not None and context.input_source == str(getattr(element, "id", "")):
        return InputRef(str(element.id))
    params = getattr(element, "params", None) or {}
    if "wave" in params:
        spec = tuple(
            (str(key), value)
            for key, value in sorted(params.items(), key=lambda item: str(item[0]))
            if value is not None and isinstance(value, (str, int, float, bool))
        )
        if spec:
            return WaveformRef(spec)
    return Const(_value_param(element, *names, default=default))


@dataclass(frozen=True)
class ContributionContext:
    """残差贡献的上下文（只读）。"""

    dt: float | None = None
    time: float = 0.0
    integration: str = "backward_euler"
    state: Mapping[str, float] = field(default_factory=dict)
    input_source: str | None = None

    def voltage(self, node_id: str) -> Expr:
        return _node_voltage(node_id)


@dataclass(frozen=True)
class NodeCurrent:
    """一条 KCL 节点电流贡献：节点 residual 加上 expr。"""

    node: str
    expr: Expr


@dataclass(frozen=True)
class InitialCondition:
    """一个变量的初值（x_prev 的历史初值）。"""

    name: str
    value: float


class ComponentContributor(Protocol):
    """元件残差贡献者协议。"""

    kind: str

    def declare_variables(
        self, element: Any, context: ContributionContext
    ) -> tuple[Variable, ...]:
        ...

    def contribute_residuals(
        self, element: Any, context: ContributionContext
    ) -> tuple[ResidualEquation | NodeCurrent, ...]:
        ...

    def initial_conditions(
        self, element: Any, context: ContributionContext
    ) -> tuple[InitialCondition, ...]:
        ...

    def describe_capabilities(self) -> tuple[str, ...]:
        ...


@dataclass(frozen=True)
class _BaseContributor:
    kind: str
    equation_kind: str = "algebraic"

    def declare_variables(self, element: Any, context: ContributionContext):
        return ()

    def contribute_residuals(self, element: Any, context: ContributionContext):
        return ()

    def initial_conditions(self, element: Any, context: ContributionContext):
        return ()

    def describe_capabilities(self) -> tuple[str, ...]:
        return ("residual", "algebraic")


@dataclass(frozen=True)
class _ResistorContributor(_BaseContributor):
    kind: str = "resistor"

    def contribute_residuals(self, element: Any, context: ContributionContext):
        conductance = 1.0 / max(_value_param(element, "R", "resistance", default=1000.0), 1e-30)
        v = sub(_node_voltage(element.a), _node_voltage(element.b))
        current = mul(Const(conductance), v)
        return (NodeCurrent(element.a, current), NodeCurrent(element.b, neg(current)))


@dataclass(frozen=True)
class _InductorContributor(_BaseContributor):
    kind: str = "inductor"

    def declare_variables(self, element: Any, context: ContributionContext):
        return (Variable(branch_name(element.id), "current", "A", element.id, "inductor"),)

    def contribute_residuals(self, element: Any, context: ContributionContext):
        branch = VarRef(branch_name(element.id))
        residual = sub(
            sub(_node_voltage(element.a), _node_voltage(element.b)),
            mul(Const(_value_param(element, "L", "inductance", default=1e-3)), DotVarRef(branch_name(element.id))),
        )
        return (
            NodeCurrent(element.a, branch),
            NodeCurrent(element.b, neg(branch)),
            ResidualEquation(name=f"VL({element.id})", expr=residual, kind="differential", component=element.id),
        )

    def initial_conditions(self, element: Any, context: ContributionContext):
        return (InitialCondition(branch_name(element.id), _value_param(element, "initial", "i0", default=0.0)),)


@dataclass(frozen=True)
class _CapacitorContributor(_BaseContributor):
    kind: str = "capacitor"

    def declare_variables(self, element: Any, context: ContributionContext):
        return ()

    def contribute_residuals(self, element: Any, context: ContributionContext):
        cap = _value_param(element, "C", "capacitance", default=1e-6)
        dv = sub(DotVarRef(voltage_name(element.a)), DotVarRef(voltage_name(element.b)))
        current = mul(Const(cap), dv)
        return (NodeCurrent(element.a, current), NodeCurrent(element.b, neg(current)))

    def initial_conditions(self, element: Any, context: ContributionContext):
        return (InitialCondition(voltage_name(element.a), _value_param(element, "v0", default=0.0)),)


def _control_nodes(element: Any) -> tuple[str, str]:
    """取压控元件的两个控制端；兼容对象属性与 legacy 参数键。"""
    params = getattr(element, "params", None) or {}
    control_a = getattr(element, "control_a", None) or params.get("control_source", "")
    control_b = getattr(element, "control_b", None) or params.get("control_target", "")
    return str(control_a), str(control_b)


@dataclass(frozen=True)
class _VSourceContributor(_BaseContributor):
    kind: str = "vsource"

    def declare_variables(self, element: Any, context: ContributionContext):
        return (Variable(branch_name(element.id), "current", "A", element.id, "vsource"),)

    def contribute_residuals(self, element: Any, context: ContributionContext):
        branch = VarRef(branch_name(element.id))
        value = _source_expr(
            element, "value", "V", "voltage", default=0.0, context=context
        )
        return (
            NodeCurrent(element.a, branch),
            NodeCurrent(element.b, neg(branch)),
            ResidualEquation(
                name=f"VS({element.id})",
                expr=sub(sub(_node_voltage(element.a), _node_voltage(element.b)), value),
                kind="algebraic",
                component=element.id,
            ),
        )


@dataclass(frozen=True)
class _ISourceContributor(_BaseContributor):
    kind: str = "isource"

    def contribute_residuals(self, element: Any, context: ContributionContext):
        current = _source_expr(
            element, "value", "I", "current", default=0.0, context=context
        )
        return (NodeCurrent(element.a, current), NodeCurrent(element.b, neg(current)))


@dataclass(frozen=True)
class _VCVSContributor(_BaseContributor):
    kind: str = "vcvs"

    def declare_variables(self, element: Any, context: ContributionContext):
        return (Variable(branch_name(element.id), "current", "A", element.id, "vcvs"),)

    def contribute_residuals(self, element: Any, context: ContributionContext):
        branch = VarRef(branch_name(element.id))
        control_a, control_b = _control_nodes(element)
        gain = _value_param(element, "gain", default=1.0)
        control = sub(_node_voltage(control_a), _node_voltage(control_b))
        residual = sub(
            sub(_node_voltage(element.a), _node_voltage(element.b)),
            mul(Const(gain), control),
        )
        return (
            NodeCurrent(element.a, branch),
            NodeCurrent(element.b, neg(branch)),
            ResidualEquation(
                name=f"VCVS({element.id})",
                expr=residual,
                kind="algebraic",
                component=element.id,
            ),
        )


@dataclass(frozen=True)
class _VCCSContributor(_BaseContributor):
    kind: str = "vccs"

    def contribute_residuals(self, element: Any, context: ContributionContext):
        control_a, control_b = _control_nodes(element)
        gm = _value_param(element, "gm", "transconductance", default=0.0)
        current = mul(Const(gm), sub(_node_voltage(control_a), _node_voltage(control_b)))
        return (NodeCurrent(element.a, current), NodeCurrent(element.b, neg(current)))


@dataclass(frozen=True)
class _SwitchContributor(_BaseContributor):
    kind: str = "switch"

    def contribute_residuals(self, element: Any, context: ContributionContext):
        params = getattr(element, "params", None) or {}
        closed = bool(params.get("closed", False))
        resistance = _value_param(
            element,
            "ron" if closed else "roff",
            default=1.0e-3 if closed else 1.0e9,
        )
        conductance = 1.0 / max(abs(resistance), 1e-30)
        current = mul(Const(conductance), sub(_node_voltage(element.a), _node_voltage(element.b)))
        return (NodeCurrent(element.a, current), NodeCurrent(element.b, neg(current)))


def _diode_junction(element: Any) -> str:
    return f"Vj({element.id})"


@dataclass(frozen=True)
class _DiodeContributor(_BaseContributor):
    kind: str = "diode"

    def declare_variables(self, element: Any, context: ContributionContext):
        if _value_param(element, "rs", default=0.0) > 0.0:
            return (Variable(_diode_junction(element), "voltage", "V", element.id, "junction"),)
        return ()

    def contribute_residuals(self, element: Any, context: ContributionContext):
        junction = _diode_junction(element) if _value_param(element, "rs", default=0.0) > 0.0 else element.a
        thermal = 0.025852 * max(_value_param(element, "n", default=1.0), 1e-9)
        saturation = max(_value_param(element, "Is", "saturation", default=1e-12), 1e-30)
        vd = sub(_node_voltage(junction), _node_voltage(element.b))
        current = mul(Const(saturation), sub(exp(mul(Const(1.0 / thermal), vd)), Const(1.0)))
        contributions: list[Any] = [
            NodeCurrent(junction, current),
            NodeCurrent(element.b, neg(current)),
        ]
        if junction != element.a:
            rs = _value_param(element, "rs", default=0.0)
            series = mul(Const(1.0 / max(rs, 1e-30)), sub(_node_voltage(element.a), _node_voltage(junction)))
            contributions.extend((NodeCurrent(element.a, series), NodeCurrent(junction, neg(series))))
        return tuple(contributions)


@dataclass(frozen=True)
class _ZenerContributor(_DiodeContributor):
    kind: str = "zener"

    def contribute_residuals(self, element: Any, context: ContributionContext):
        base = list(super().contribute_residuals(element, context))
        # 反向击穿支路：Vz 附近指数的反向电流（与 Diode 正向并联）。
        junction = _diode_junction(element) if _value_param(element, "rs", default=0.0) > 0.0 else element.a
        thermal = 0.025852 * max(_value_param(element, "n", default=1.0), 1e-9)
        saturation = max(_value_param(element, "Is", "saturation", default=1e-12), 1e-30)
        vz = _value_param(element, "Vz", "breakdown", default=5.1)
        breakdown = mul(
            Const(saturation),
            exp(neg(mul(Const(1.0 / thermal), add(_node_voltage(junction), neg(_node_voltage(element.b)), Const(vz))))),
        )
        base[0] = NodeCurrent(getattr(base[0], "node"), add(getattr(base[0], "expr"), neg(breakdown)))
        return tuple(base)


@dataclass(frozen=True)
class _OpAmpContributor(_BaseContributor):
    kind: str = "opamp"

    def declare_variables(self, element: Any, context: ContributionContext):
        return (Variable(branch_name(element.id), "current", "A", element.id, "opamp"),)

    def contribute_residuals(self, element: Any, context: ContributionContext):
        branch = VarRef(branch_name(element.id))
        vp = getattr(element, "vp", None) or (getattr(element, "params", {}) or {}).get("vp", None) or "IN+"
        vn = getattr(element, "vn", None) or (getattr(element, "params", {}) or {}).get("vn", None) or "IN-"
        gain = _value_param(element, "gain", default=1.0)
        vmax = _value_param(element, "vmax", default=_value_param(element, "vcc", default=15.0))
        u = sub(_node_voltage(str(vp)), _node_voltage(str(vn)))
        value = mul(Const(vmax), tanh(mul(Const(gain / max(vmax, 1e-9)), u)))
        residual = sub(sub(_node_voltage(element.a), _node_voltage(element.b)), value)
        return (
            NodeCurrent(element.a, branch),
            NodeCurrent(element.b, neg(branch)),
            ResidualEquation(name=f"OPAMP({element.id})", expr=residual, kind="algebraic", component=element.id),
        )


@dataclass(frozen=True)
class _ComparatorContributor(_BaseContributor):
    kind: str = "comparator"

    def declare_variables(self, element: Any, context: ContributionContext):
        return (Variable(branch_name(element.id), "current", "A", element.id, "comparator"),)

    def contribute_residuals(self, element: Any, context: ContributionContext):
        branch = VarRef(branch_name(element.id))
        vp = getattr(element, "vp", None) or (getattr(element, "params", {}) or {}).get("vp", None) or "IN+"
        vn = getattr(element, "vn", None) or (getattr(element, "params", {}) or {}).get("vn", None) or "IN-"
        vmax = _value_param(element, "vmax", default=_value_param(element, "vcc", default=5.0))
        u = sub(_node_voltage(str(vp)), _node_voltage(str(vn)))
        value = mul(Const(vmax), tanh(mul(Const(1000.0 / max(vmax, 1e-9)), u)))
        residual = sub(sub(_node_voltage(element.a), _node_voltage(element.b)), value)
        return (
            NodeCurrent(element.a, branch),
            NodeCurrent(element.b, neg(branch)),
            ResidualEquation(name=f"COMP({element.id})", expr=residual, kind="algebraic", component=element.id),
        )


def _linear_branch_contributor(kind: str) -> _BaseContributor:
    """兼容旧内部入口：为未覆写的种类返回空壳（保留接口形状）。"""
    return _BaseContributor(kind=kind)


def _default_contributors() -> tuple[Any, ...]:
    """每次调用新建（不保留模块级可变单例，遵守 A3）。"""
    return (
        _ResistorContributor(),
        _CapacitorContributor(),
        _InductorContributor(),
        _VSourceContributor(),
        _ISourceContributor(),
        _VCVSContributor(),
        _VCCSContributor(),
        _SwitchContributor(),
        _DiodeContributor(),
        _ZenerContributor(),
        _OpAmpContributor(),
        _ComparatorContributor(),
    )


def get_contributor(kind: str) -> Any | None:
    """按元件种类取贡献者；未知种类返回 None。"""
    for contributor in _default_contributors():
        if contributor.kind == str(kind).lower():
            return contributor
    return None


def contributor_kinds() -> tuple[str, ...]:
    """已注册的元件种类（12 类）。"""
    return tuple(sorted(item.kind for item in _default_contributors()))


__all__ = [
    "ComponentContributor",
    "ContributionContext",
    "InitialCondition",
    "NodeCurrent",
    "get_contributor",
    "contributor_kinds",
    "voltage_name",
    "branch_name",
]
