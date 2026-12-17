"""P3 方程提供者：把 CompiledModel 的组件描述映射为 EquationProgram。

当前最小垂直切片覆盖：
- circuit：MNA，电阻、电容、电压源、电流源、电感（后向欧拉/梯形/Gear2）；
- signal：信号流链，源节点、求和节点、增益节点/边。
未支持的类型返回可定位诊断，不静默跳过。
"""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, Protocol

from ...compute.integration import (
    capacitor_companion,
    inductor_companion,
    normalize_integration,
)
from ...compute.waveform import waveform_value
from ...domain.circuit_lowering import lower_circuit_model
from ..compiled_model import CompiledModel
from .contributors import ContributionContext, NodeCurrent, get_contributor
from .expr import Const, VarRef, add as _add_expr
from .ir import (
    Equation,
    EquationContext,
    EquationDiagnostic,
    EquationProgram,
    ResidualEquation,
    Term,
    Variable,
)


class EquationProvider(Protocol):
    """方程提供者协议。"""

    name: str

    def supports(self, model: CompiledModel) -> bool:
        ...

    def build(
        self, model: CompiledModel, context: EquationContext | None = None
    ) -> EquationProgram:
        ...


def _get(mapping: Any, key: str, default: Any = None) -> Any:
    try:
        return mapping.get(key, default)
    except AttributeError:
        return default


def _contributor_edge(edge: Any) -> Any:
    """把 Provider 的边描述桥接成 contributor 约定的 a/b 命名。"""
    return SimpleNamespace(
        id=edge.id,
        kind=edge.kind,
        params=edge.params,
        a=edge.source,
        b=edge.target,
        control_a=getattr(edge, "control_a", None),
        control_b=getattr(edge, "control_b", None),
        vp=getattr(edge, "vp", None),
        vn=getattr(edge, "vn", None),
    )


def _float_param(
    edge: Any,
    name: str,
    default: float,
    diagnostics: list[EquationDiagnostic],
) -> float:
    raw = _get(edge.params, name, default)
    try:
        value = float(raw)
    except (TypeError, ValueError):
        diagnostics.append(
            EquationDiagnostic(
                code="invalid_parameter",
                message=f"元件 {edge.id!r} 的参数 {name!r} 不是数值：{raw!r}",
                component=edge.id,
                parameter=name,
            )
        )
        return default
    if name in {"R", "L"} and value <= 0.0:
        diagnostics.append(
            EquationDiagnostic(
                code="invalid_parameter",
                message=f"元件 {edge.id!r} 的参数 {name!r} 必须大于 0，得到 {value!r}",
                component=edge.id,
                parameter=name,
            )
        )
    if name == "C" and value < 0.0:
        diagnostics.append(
            EquationDiagnostic(
                code="invalid_parameter",
                message=f"元件 {edge.id!r} 的电容必须非负，得到 {value!r}",
                component=edge.id,
                parameter=name,
            )
        )
    return value


def _node_voltage_name(node: Any) -> str | None:
    if node.kind == "ground":
        return None
    return f"V({node.id})"


def _add_term(
    equations: dict[str, list[Term]],
    node_id: str,
    variable: str | None,
    coefficient: float,
) -> None:
    if variable is None or coefficient == 0.0 or node_id not in equations:
        return
    equations[node_id].append(Term(variable, coefficient))


def _add_rhs(equations: dict[str, float], node_id: str, value: float) -> None:
    if node_id not in equations:
        return
    equations[node_id] = equations.get(node_id, 0.0) + value


def _branch_variable(edge: Any, variable_names: set[str]) -> str | None:
    name = f"I({edge.id})"
    return name if name in variable_names else None


def _history_depth(state: dict[str, float], prefix: str, edge_id: str) -> int:
    """返回该元件是否已有上一解（0/1），用于启动阶段降阶。"""
    return 1 if f"{prefix}1:{edge_id}" in state else 0


def _build_dae_program(
    model: CompiledModel,
    ctx: EquationContext,
    lowered_nodes: tuple[Any, ...],
    lowered_edges: tuple[Any, ...],
    variables: tuple[Variable, ...],
    diagnostics: list[EquationDiagnostic],
    integration: str,
) -> EquationProgram:
    """构造 residual-only 的 DAE 方程程序：时间离散系数由运行期注入。"""
    state = ctx.state_dict()
    variable_names = {item.name for item in variables}
    ground_nodes = tuple(
        node for node in lowered_nodes if getattr(node, "kind", "") == "ground"
    )
    ground_variables: list[Variable] = []
    for node in ground_nodes:
        name = f"V({node.id})"
        if name not in variable_names:
            ground_variables.append(
                Variable(
                    name=name,
                    kind="voltage",
                    unit="V",
                    owner=node.id,
                    description="ground",
                )
            )
            variable_names.add(name)
    variables = variables + tuple(ground_variables)
    extension_variables: list[Variable] = []
    residuals: list[ResidualEquation] = []
    node_currents: dict[str, list[Any]] = {}
    initial_values: list[tuple[str, float]] = []

    for edge in lowered_edges:
        if not getattr(edge, "enabled", True):
            continue
        contributor = get_contributor(str(edge.kind).lower())
        if contributor is None:
            diagnostics.append(
                EquationDiagnostic(
                    code="unsupported_edge_kind",
                    message=f"电路方程切片暂不支持元件类型 {edge.kind!r}（{edge.id}）",
                    component=edge.id,
                    parameter="kind",
                )
            )
            continue
        contributor_edge = _contributor_edge(edge)
        contribution_context = ContributionContext(
            dt=ctx.dt,
            time=ctx.time,
            integration=integration,
            state=state,
            input_source=getattr(ctx, "input_source", None),
        )
        for variable in contributor.declare_variables(
            contributor_edge, contribution_context
        ):
            if variable.name not in variable_names:
                extension_variables.append(variable)
                variable_names.add(variable.name)
        for contribution in contributor.contribute_residuals(
            contributor_edge, contribution_context
        ):
            if isinstance(contribution, NodeCurrent):
                node_currents.setdefault(contribution.node, []).append(
                    contribution.expr
                )
            else:
                residuals.append(contribution)
        for condition in contributor.initial_conditions(
            contributor_edge, contribution_context
        ):
            initial_values.append((condition.name, float(condition.value)))

    ground_ids = {
        node.id for node in lowered_nodes if getattr(node, "kind", "") == "ground"
    }
    for node in lowered_nodes:
        if node.id in ground_ids:
            continue
        expressions = node_currents.pop(node.id, [])
        combined = Const(0.0)
        for expression in expressions:
            combined = _add_expr(combined, expression)
        residuals.append(
            ResidualEquation(
                name=f"KCL({node.id})",
                expr=combined,
                kind="algebraic",
                component=node.id,
            )
        )
    for node_id in sorted(node_currents):
        if node_id in ground_ids:
            continue
        combined = Const(0.0)
        for expression in node_currents[node_id]:
            combined = _add_expr(combined, expression)
        residuals.append(
            ResidualEquation(
                name=f"KCL({node_id})",
                expr=combined,
                kind="algebraic",
                component=node_id,
            )
        )
    for node in ground_nodes:
        residuals.append(
            ResidualEquation(
                name=f"GND({node.id})",
                expr=VarRef(f"V({node.id})"),
                kind="algebraic",
                component=node.id,
            )
        )

    return EquationProgram(
        mode=model.mode,
        variables=variables + tuple(extension_variables),
        equations=(),
        residuals=tuple(residuals),
        initial_values=tuple(initial_values),
        constraints=(),
        diagnostics=tuple(diagnostics),
        metadata=(
            ("provider", "circuit-mna"),
            ("dae", True),
            ("integration", integration),
            ("node_count", len(model.nodes)),
            ("edge_count", len(model.edges)),
        ),
    )


@dataclass(frozen=True)
class CircuitEquationProvider:
    """电路 MNA 方程提供者。"""

    name: str = "circuit-mna"

    def supports(self, model: CompiledModel) -> bool:
        return model.mode == "circuit"

    def build(
        self, model: CompiledModel, context: EquationContext | None = None
    ) -> EquationProgram:
        ctx = context or EquationContext()
        diagnostics: list[EquationDiagnostic] = []
        lowered = lower_circuit_model(model.nodes, model.edges, getattr(model, "blocks", ()))
        for item in lowered.diagnostics:
            diagnostics.append(
                EquationDiagnostic(
                    code=item.code,
                    message=item.message,
                    severity=item.severity,
                    component=item.component,
                    port=item.port,
                )
            )
        lowered_nodes = tuple(
            SimpleNamespace(
                id=node.id,
                name=node.name,
                kind="ground" if node.ground else "node",
            )
            for node in lowered.nodes
        )
        lowered_edges = tuple(
            SimpleNamespace(
                id=element.id,
                name=element.name,
                kind=element.kind,
                source=element.a,
                target=element.b,
                params=element.params,
                pins=element.pins,
                from_device=element.from_device,
                enabled=True,
            )
            for element in lowered.elements
        )
        state = ctx.state_dict()
        integration = normalize_integration(ctx.integration or model.integration)
        if integration not in {"backward_euler", "trapezoidal", "gear2"}:
            diagnostics.append(
                EquationDiagnostic(
                    code="unsupported_integration",
                    message=f"未知积分方法 {integration!r}，回退到后向欧拉",
                )
            )
            integration = "backward_euler"
        variables = tuple(
            Variable(
                name=item.name,
                kind=item.kind,
                unit="V" if item.kind == "voltage" else ("A" if item.kind == "current" else ""),
                owner=item.owner_id,
                description=item.owner_kind,
            )
            for item in model.dof_layout
        )
        variable_names = {item.name for item in variables}
        if getattr(ctx, "dae", False):
            return _build_dae_program(
                model,
                ctx,
                lowered_nodes,
                lowered_edges,
                variables,
                diagnostics,
                integration,
            )
        nodes_by_id = {node.id: node for node in lowered_nodes}
        non_ground = [node for node in lowered_nodes if node.kind != "ground"]
        equations: dict[str, list[Term]] = {node.id: [] for node in non_ground}
        rhs: dict[str, float] = {node.id: 0.0 for node in non_ground}
        branch_equations: list[Equation] = []
        extension_residuals: list[ResidualEquation] = []
        extension_initial_values: list[tuple[str, float]] = []
        extension_variables: list[Variable] = []
        extension_node_currents: dict[str, list] = {}

        for edge in lowered_edges:
            if not edge.enabled:
                continue
            source = nodes_by_id.get(edge.source)
            target = nodes_by_id.get(edge.target)
            if source is None or target is None:
                diagnostics.append(
                    EquationDiagnostic(
                        code="missing_endpoint",
                        message=f"元件 {edge.id!r} 的端点不存在：{edge.source!r} -> {edge.target!r}",
                        component=edge.id,
                    )
                )
                continue
            vs = _node_voltage_name(source)
            vt = _node_voltage_name(target)
            kind = edge.kind.lower()

            if kind == "resistor":
                resistance = _float_param(edge, "R", 1000.0, diagnostics)
                if resistance <= 0.0:
                    continue
                conductance = 1.0 / resistance
                _add_term(equations, edge.source, vs, conductance)
                _add_term(equations, edge.source, vt, -conductance)
                _add_term(equations, edge.target, vs, -conductance)
                _add_term(equations, edge.target, vt, conductance)
                continue

            if kind == "capacitor":
                capacitance = _float_param(edge, "C", 1.0e-6, diagnostics)
                if capacitance < 0.0:
                    continue
                if ctx.dt is None or ctx.dt <= 0.0:
                    # 直流工作点：电容开路，不贡献 KCL。
                    continue
                previous = float(
                    state.get(f"v:{edge.id}", _get(edge.params, "v0", 0.0))
                )
                conductance, equivalent_current = capacitor_companion(
                    capacitance,
                    ctx.dt,
                    integration,
                    _history_depth(state, "v", edge.id),
                    previous,
                    state.get(f"i:{edge.id}"),
                    state.get(f"v1:{edge.id}"),
                )
                _add_term(equations, edge.source, vs, conductance)
                _add_term(equations, edge.source, vt, -conductance)
                _add_term(equations, edge.target, vs, -conductance)
                _add_term(equations, edge.target, vt, conductance)
                _add_rhs(rhs, edge.source, equivalent_current)
                _add_rhs(rhs, edge.target, -equivalent_current)
                continue

            if kind == "vsource":
                branch = _branch_variable(edge, variable_names)
                if branch is None:
                    diagnostics.append(
                        EquationDiagnostic(
                            code="missing_branch_variable",
                            message=f"电压源 {edge.id!r} 缺少支路电流变量",
                            component=edge.id,
                        )
                    )
                    continue
                _add_term(equations, edge.source, branch, 1.0)
                _add_term(equations, edge.target, branch, -1.0)
                terms = []
                if vs is not None:
                    terms.append(Term(vs, 1.0))
                if vt is not None:
                    terms.append(Term(vt, -1.0))
                value = float(waveform_value(edge.params, ctx.time))
                branch_equations.append(
                    Equation(
                        name=f"VS({edge.id})",
                        terms=tuple(terms),
                        rhs=value,
                        kind="algebraic",
                        component=edge.id,
                    )
                )
                continue

            if kind == "isource":
                value = float(waveform_value(edge.params, ctx.time))
                _add_rhs(rhs, edge.source, -value)
                _add_rhs(rhs, edge.target, value)
                continue

            if kind == "inductor":
                branch = _branch_variable(edge, variable_names)
                if branch is None:
                    diagnostics.append(
                        EquationDiagnostic(
                            code="missing_branch_variable",
                            message=f"电感 {edge.id!r} 缺少支路电流变量",
                            component=edge.id,
                        )
                    )
                    continue
                _add_term(equations, edge.source, branch, 1.0)
                _add_term(equations, edge.target, branch, -1.0)
                inductance = _float_param(edge, "L", 1.0e-3, diagnostics)
                if inductance <= 0.0:
                    continue
                terms = []
                if vs is not None:
                    terms.append(Term(vs, 1.0))
                if vt is not None:
                    terms.append(Term(vt, -1.0))
                if ctx.dt is not None and ctx.dt > 0.0:
                    previous = float(
                        state.get(f"i:{edge.id}", _get(edge.params, "initial", 0.0))
                    )
                    coefficient, rhs_value = inductor_companion(
                        inductance,
                        ctx.dt,
                        integration,
                        _history_depth(state, "i", edge.id),
                        state.get(f"v:{edge.id}"),
                        previous,
                        state.get(f"i1:{edge.id}"),
                    )
                    terms.append(Term(branch, -coefficient))
                else:
                    rhs_value = 0.0
                branch_equations.append(
                    Equation(
                        name=f"VL({edge.id})",
                        terms=tuple(terms),
                        rhs=rhs_value,
                        kind="differential",
                        component=edge.id,
                    )
                )
                continue

            contributor = get_contributor(kind)
            if contributor is not None:
                contributor_edge = _contributor_edge(edge)
                contribution_context = ContributionContext(
                    dt=ctx.dt,
                    time=ctx.time,
                    integration=integration,
                    state=state,
                )
                for variable in contributor.declare_variables(contributor_edge, contribution_context):
                    if variable.name not in variable_names:
                        extension_variables.append(variable)
                        variable_names.add(variable.name)
                for contribution in contributor.contribute_residuals(contributor_edge, contribution_context):
                    if isinstance(contribution, NodeCurrent):
                        extension_node_currents.setdefault(contribution.node, []).append(
                            contribution.expr
                        )
                    else:
                        extension_residuals.append(contribution)
                for condition in contributor.initial_conditions(contributor_edge, contribution_context):
                    extension_initial_values.append((condition.name, float(condition.value)))
                continue

            diagnostics.append(
                EquationDiagnostic(
                    code="unsupported_edge_kind",
                    message=f"电路方程切片暂不支持元件类型 {edge.kind!r}（{edge.id}）",
                    component=edge.id,
                    parameter="kind",
                )
            )

        for node_id, expressions in extension_node_currents.items():
            combined = expressions[0]
            for expression in expressions[1:]:
                combined = _add_expr(combined, expression)
            extension_residuals.append(
                ResidualEquation(
                    name=f"KCL({node_id})",
                    expr=combined,
                    kind="algebraic",
                    component=node_id,
                )
            )

        kcl_equations = [
            Equation(
                name=f"KCL({node.id})",
                terms=tuple(equations[node.id]),
                rhs=rhs[node.id],
                kind="algebraic",
                component=node.id,
            )
            for node in non_ground
        ]
        return EquationProgram(
            mode=model.mode,
            variables=variables + tuple(extension_variables),
            equations=tuple(kcl_equations + branch_equations),
            residuals=tuple(extension_residuals),
            initial_values=tuple(extension_initial_values),
            constraints=(),
            diagnostics=tuple(diagnostics),
            metadata=(
                ("provider", self.name),
                ("time", ctx.time),
                ("dt", ctx.dt),
                ("node_count", len(model.nodes)),
                ("edge_count", len(model.edges)),
            ),
        )


@dataclass(frozen=True)
class SignalEquationProvider:
    """信号流方程提供者（源、求和、增益）。"""

    name: str = "signal-flow"

    def supports(self, model: CompiledModel) -> bool:
        return model.mode == "signal"

    def build(
        self, model: CompiledModel, context: EquationContext | None = None
    ) -> EquationProgram:
        ctx = context or EquationContext()
        diagnostics: list[EquationDiagnostic] = []
        variables = tuple(
            Variable(
                name=item.name,
                kind=item.kind,
                owner=item.owner_id,
                description=item.owner_kind,
            )
            for item in model.dof_layout
        )
        by_node = {item.owner_id: item.name for item in model.dof_layout}
        incoming: dict[str, list[Any]] = {}
        for edge in model.edges:
            if edge.enabled:
                incoming.setdefault(edge.target, []).append(edge)

        equations: list[Equation] = []
        for node in model.nodes:
            name = by_node.get(node.id)
            if name is None:
                diagnostics.append(
                    EquationDiagnostic(
                        code="missing_signal_variable",
                        message=f"信号节点 {node.id!r} 没有对应变量",
                        component=node.id,
                    )
                )
                continue
            data_voltage = _get(node.data, "voltage", None)
            node_gain = float(_get(node.params, "gain", 1.0))
            incoming_edges = incoming.get(node.id, [])
            if data_voltage is not None or node.kind in {"manual", "source"}:
                value = float(data_voltage if data_voltage is not None else _get(node.params, "voltage", 0.0))
                equations.append(
                    Equation(
                        name=f"SIG({node.id})",
                        terms=(Term(name, 1.0),),
                        rhs=value,
                        component=node.id,
                    )
                )
                continue
            if incoming_edges:
                terms = [Term(name, 1.0)]
                for edge in incoming_edges:
                    source_name = by_node.get(edge.source)
                    if source_name is None:
                        diagnostics.append(
                            EquationDiagnostic(
                                code="missing_signal_variable",
                                message=f"信号边 {edge.id!r} 的源节点 {edge.source!r} 没有变量",
                                component=edge.id,
                            )
                        )
                        continue
                    edge_gain = float(_get(edge.params, "gain", 1.0))
                    terms.append(Term(source_name, -node_gain * edge_gain))
                equations.append(
                    Equation(
                        name=f"SIG({node.id})",
                        terms=tuple(terms),
                        rhs=0.0,
                        component=node.id,
                    )
                )
                continue
            equations.append(
                Equation(
                    name=f"SIG({node.id})",
                    terms=(Term(name, 1.0),),
                    rhs=0.0,
                    component=node.id,
                )
            )
        return EquationProgram(
            mode=model.mode,
            variables=variables,
            equations=tuple(equations),
            constraints=(),
            diagnostics=tuple(diagnostics),
            metadata=(
                ("provider", self.name),
                ("time", ctx.time),
                ("node_count", len(model.nodes)),
                ("edge_count", len(model.edges)),
            ),
        )


def default_providers() -> tuple[EquationProvider, ...]:
    """返回内置提供者顺序。"""

    return (CircuitEquationProvider(), SignalEquationProvider())
