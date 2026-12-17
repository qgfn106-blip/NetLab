"""ModelCompiler：Model → CompiledModel 的唯一编译入口。

组件目录和自由度布局由 Compiler Provider 解析，本模块不导入 Compute 实现；
编译完成后可挂接 EquationCompiler 生成方程产物（统一计算链路）。
"""
from __future__ import annotations

from typing import Any, Sequence

from ..common.limits import ValidationError
from ..domain.instances import (
    EdgeDesc,
    FrozenSequence,
    NodeDesc,
    deep_freeze,
    deep_thaw,
    stable_fingerprint,
)
from .compiled_model import (
    COMPILER_VERSION,
    CompiledModel,
    topological_order,
)
from .contracts import (
    ComponentDescriptor,
    ProviderRegistry,
    VariableDescriptor,
)
from .providers import default_providers


class ModelCompiler:
    """确定性编译 Model；同一 Model + 同一编译器版本始终得到相同指纹。"""

    def __init__(self, providers: Sequence[Any] | None = None, *, compile_equations: bool = True) -> None:
        self.registry = ProviderRegistry(tuple(providers) if providers is not None else default_providers())
        self.compile_equations = compile_equations
        self._equation_compiler: Any = None

    def compile(self, model: "Any", *, solver_options: dict[str, Any] | None = None) -> CompiledModel:
        payload = model.to_payload()
        # 独立复制：编译产物不持有 Model 的字段/容器引用。
        nodes = tuple(NodeDesc.from_payload(item) for item in payload["nodes"])
        edges = tuple(EdgeDesc.from_payload(item) for item in payload["edges"])
        blocks = deep_freeze(payload["blocks"])
        diagnostics: list[dict[str, Any]] = []

        node_index: dict[str, int] = {}
        for index, node in enumerate(nodes):
            if node.id in node_index:
                diagnostics.append(
                    {
                        "severity": "error",
                        "code": "duplicate_node_id",
                        "message": f"节点 id 重复：{node.id}",
                        "entity": node.id,
                    }
                )
            node_index[node.id] = index
        edge_index: dict[str, int] = {}
        for index, edge in enumerate(edges):
            if edge.id in edge_index:
                diagnostics.append(
                    {
                        "severity": "error",
                        "code": "duplicate_edge_id",
                        "message": f"连接 id 重复：{edge.id}",
                        "entity": edge.id,
                    }
                )
            edge_index[edge.id] = index
            if edge.source not in node_index or edge.target not in node_index:
                diagnostics.append(
                    {
                        "severity": "error",
                        "code": "missing_endpoint",
                        "message": f"连接 {edge.id} 的端点不存在",
                        "entity": edge.id,
                    }
                )

        if model.mode == "circuit":
            # 电路模式用 MNA 求解，物理闭环由方程系统处理，不属于拓扑代数环。
            order, has_cycle = tuple(node_index), False
        else:
            order, has_cycle = topological_order(tuple(node_index), edges)
        if has_cycle:
            diagnostics.append(
                {
                    "severity": "warning",
                    "code": "cycle_detected",
                    "message": "拓扑含环，执行顺序退回声明顺序",
                    "entity": "",
                }
            )

        adjacency: dict[str, list[str]] = {node_id: [] for node_id in node_index}
        for edge in edges:
            if edge.enabled and edge.source in adjacency:
                adjacency[edge.source].append(edge.target)

        components: list[ComponentDescriptor] = []
        provider = self.registry.provider_for(model.mode)
        if provider is None:
            diagnostics.append(
                {
                    "severity": "error",
                    "code": "unsupported_mode",
                    "message": f"没有可处理模式 {model.mode} 的编译器 Provider",
                    "entity": model.mode,
                }
            )
        for node in nodes:
            spec = self.registry.resolve_component(model.mode, "node", node.kind)
            components.append(
                ComponentDescriptor(
                    entity="node",
                    id=node.id,
                    kind=node.kind,
                    executor=spec.executor,
                    label=spec.label,
                    params_digest=stable_fingerprint(deep_thaw(node.params)),
                    inputs=spec.inputs,
                    outputs=spec.outputs,
                )
            )
        for edge in edges:
            spec = self.registry.resolve_component(model.mode, "edge", edge.kind)
            components.append(
                ComponentDescriptor(
                    entity="edge",
                    id=edge.id,
                    kind=edge.kind,
                    executor=spec.executor,
                    label=spec.label,
                    params_digest=stable_fingerprint(deep_thaw(edge.params)),
                    inputs=spec.inputs,
                    outputs=spec.outputs,
                )
            )

        variables: list[VariableDescriptor] = []
        if provider is not None:
            variables.extend(
                provider.build_variables(model.mode, nodes, edges, order=order, blocks=blocks)
            )

        equation_structure = {
            "method": "modified_nodal_analysis" if model.mode == "circuit" else "signal_flow",
            "node_equations": len(variables) if model.mode != "circuit" else sum(1 for node in nodes if node.kind != "ground"),
            "branch_equations": sum(1 for variable in variables if variable.kind == "current"),
            "variable_count": len(variables),
        }
        assembly_plan = (
            "validate_topology",
            "build_node_components",
            "build_edge_methods",
            "build_dof_layout",
            "initialize_runtime_state",
        )
        diagnostics_frozen = FrozenSequence(deep_freeze(item) for item in diagnostics)
        compiled = CompiledModel(
            mode=model.mode,
            integration=model.integration,
            solve_algebraic=model.solve_algebraic,
            nodes=nodes,
            edges=edges,
            blocks=blocks,
            node_index=deep_freeze(node_index),
            edge_index=deep_freeze(edge_index),
            adjacency=deep_freeze(adjacency),
            order=order,
            components=tuple(components),
            dof_layout=tuple(variables),
            equation_structure=deep_freeze(equation_structure),
            assembly_plan=assembly_plan,
            compiler_version=COMPILER_VERSION,
            model_fingerprint=model.fingerprint,
            diagnostics=diagnostics_frozen,
        )
        if self.compile_equations and not compiled.has_errors:
            object.__setattr__(compiled, "equation_program", self._compile_equations(compiled, solver_options))
        return compiled

    def _compile_equations(self, compiled: CompiledModel, solver_options: dict[str, Any] | None) -> Any:
        # 延迟导入：EquationCompiler 依赖 compiler.compiled_model，避免模块加载环。
        if self._equation_compiler is None:
            from .equations.compiler import EquationCompiler

            self._equation_compiler = EquationCompiler()
        try:
            return self._equation_compiler.compile(compiled, solver_options=solver_options)
        except Exception as exc:  # 方程编译失败必须留下正式诊断产物
            from .equations.compiler import CompiledEquationModel

            return CompiledEquationModel.failure(
                compiled,
                code="equation_compile_exception",
                message=str(exc),
            )


def compile_model(model: "Any", *, solver_options: dict[str, Any] | None = None) -> CompiledModel:
    """兼容旧函数入口，等价于 ModelCompiler().compile(model)。"""
    return ModelCompiler().compile(model, solver_options=solver_options)
