"""CompiledModel：Model 的独立、静态、可复现编译产物。

本模块位于 Compiler 边界内，不导入任何 Compute 实现。组件目录由
Provider 解析后以纯数据描述写入 CompiledModel，Runtime 只消费编译字段。
"""
from __future__ import annotations

import copy
from collections import deque
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any, Mapping

from ..common.limits import ComputeError, ValidationError
from ..domain.instances import (
    EdgeDesc,
    FrozenMapping,
    FrozenSequence,
    NodeDesc,
    deep_freeze,
    deep_thaw,
    stable_fingerprint,
)
from .contracts import ComponentDescriptor, VariableDescriptor

if TYPE_CHECKING:  # 仅类型引用，避免 model <-> compiler 静态循环
    from ..domain.model import Model

COMPILER_VERSION = "model-compiler/1.0.0"


def _diagnostic_field(item: Any, field: str, default: Any = None) -> Any:
    if isinstance(item, Mapping):
        return item.get(field, default)
    return getattr(item, field, default)


def _diagnostic_is_error(item: Any) -> bool:
    if hasattr(item, "is_error"):
        return bool(item.is_error)
    return str(_diagnostic_field(item, "severity", "error")) == "error"


def topological_order(node_ids: tuple[str, ...], edges: tuple[EdgeDesc, ...]) -> tuple[tuple[str, ...], bool]:
    known = set(node_ids)
    indegree = {node_id: 0 for node_id in node_ids}
    outgoing: dict[str, list[str]] = {node_id: [] for node_id in node_ids}
    for edge in edges:
        # 禁用边不参与执行，延迟边只影响求值时序而非拓扑依赖；
        # 两者都不得计入依赖计数，否则会把可执行网络误判为代数环。
        if not edge.enabled or edge.delay:
            continue
        if edge.source in known and edge.target in known:
            outgoing[edge.source].append(edge.target)
            indegree[edge.target] += 1
    ready = deque(node_id for node_id in node_ids if indegree[node_id] == 0)
    ordered: list[str] = []
    while ready:
        current = ready.popleft()
        ordered.append(current)
        for target in outgoing.get(current, ()):
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)
    has_cycle = len(ordered) != len(node_ids)
    return (tuple(ordered) if not has_cycle else tuple(node_ids), has_cycle)


@dataclass(frozen=True)
class CompiledModel:
    mode: str
    integration: str
    solve_algebraic: bool
    nodes: tuple[NodeDesc, ...]
    edges: tuple[EdgeDesc, ...]
    blocks: FrozenSequence
    node_index: FrozenMapping
    edge_index: FrozenMapping
    adjacency: FrozenMapping
    order: tuple[str, ...]
    components: tuple[ComponentDescriptor, ...]
    dof_layout: tuple[VariableDescriptor, ...]
    equation_structure: FrozenMapping
    assembly_plan: tuple[str, ...]
    compiler_version: str
    model_fingerprint: str
    diagnostics: FrozenSequence
    fingerprint: str = ""
    equation_program: Any = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "nodes", tuple(self.nodes))
        object.__setattr__(self, "edges", tuple(self.edges))
        object.__setattr__(self, "order", tuple(self.order))
        object.__setattr__(self, "components", tuple(self.components))
        object.__setattr__(self, "dof_layout", tuple(self.dof_layout))
        object.__setattr__(self, "assembly_plan", tuple(self.assembly_plan))
        for name in ("node_index", "edge_index", "adjacency", "equation_structure"):
            if not isinstance(getattr(self, name), FrozenMapping):
                object.__setattr__(self, name, FrozenMapping(getattr(self, name)))
        if not isinstance(self.blocks, FrozenSequence):
            object.__setattr__(self, "blocks", FrozenSequence(self.blocks))
        if not isinstance(self.diagnostics, FrozenSequence):
            object.__setattr__(self, "diagnostics", FrozenSequence(self.diagnostics))
        if not self.fingerprint:
            object.__setattr__(self, "fingerprint", stable_fingerprint(self.manifest()))

    def manifest(self) -> dict[str, Any]:
        return {
            "compiler_version": self.compiler_version,
            "model_fingerprint": self.model_fingerprint,
            "mode": self.mode,
            "integration": self.integration,
            "solve_algebraic": self.solve_algebraic,
            "nodes": [node.to_model_fields() for node in self.nodes],
            "edges": [edge.to_model_fields() for edge in self.edges],
            "blocks": deep_thaw(self.blocks),
            "node_index": deep_thaw(self.node_index),
            "edge_index": deep_thaw(self.edge_index),
            "adjacency": deep_thaw(self.adjacency),
            "order": list(self.order),
            "components": [asdict(component) for component in self.components],
            "dof_layout": [asdict(variable) for variable in self.dof_layout],
            "equation_structure": deep_thaw(self.equation_structure),
            "assembly_plan": list(self.assembly_plan),
            "diagnostics": deep_thaw(self.diagnostics),
        }

    def execution_payload(self) -> dict[str, Any]:
        """从编译字段合成 Runtime 所需的独立场景载荷（不含任何活对象）。"""
        return {
            "mode": self.mode,
            "integration": self.integration,
            "solve_algebraic": self.solve_algebraic,
            "nodes": [node.to_model_fields() for node in self.nodes],
            "edges": [edge.to_model_fields() for edge in self.edges],
            "blocks": deep_thaw(self.blocks),
        }

    def create_runtime(
        self,
        *,
        initial_state: Mapping[str, Any] | None = None,
        block_instances: Any = None,
        solver_options: Any = None,
        backend: Any = None,
        backend_preference: str = "auto",
    ) -> Any:
        from ..runtime.runtime import Runtime

        if self.has_errors:
            detail = "；".join(
                str(getattr(item, "message", item)) for item in self.equation_errors
            )
            if detail:
                raise ComputeError(
                    f"CompiledModel 存在编译错误，拒绝创建 Runtime：{detail}"
                )
            raise ValidationError("CompiledModel 存在编译错误，拒绝创建 Runtime")
        return Runtime(
            self,
            initial_state=initial_state,
            block_instances=block_instances,
            solver_options=solver_options,
            backend=backend,
            backend_preference=backend_preference,
        )

    def to_payload(self) -> dict[str, Any]:
        return self.execution_payload()

    @property
    def cache_key(self) -> str:
        """稳定缓存键：同一 Model + 同一编译器版本得到相同值。"""
        return self.fingerprint

    @property
    def equation_status(self) -> str:
        """方程产物状态：not_compiled / unsupported / failed / compiled。

        编译成功与失败、以及“后端不支持该模型”必须是可区分状态，不能用
        错误字典或静默回退冒充编译成功。
        """
        program = self.equation_program
        if program is None:
            return "not_compiled"
        if isinstance(program, Mapping) and program.get("error"):
            return "failed"
        diagnostics = getattr(program, "diagnostics", ()) or ()
        errors = [item for item in diagnostics if _diagnostic_is_error(item)]
        provider = str(getattr(program, "provider", "") or "")
        codes = [str(_diagnostic_field(item, "code", "")) for item in errors]
        unsupported_codes = [code for code in codes if code.startswith("unsupported")]
        if errors and len(unsupported_codes) == len(codes):
            # 后端能力缺失不是模型编译失败：允许 Runtime 选择受支持的专业后端，
            # 但不得把它报告为 equation-program 编译成功。
            return "unsupported"
        if errors:
            return "failed"
        return "unsupported" if provider == "" else "compiled"

    @property
    def equation_errors(self) -> tuple[Any, ...]:
        """方程编译错误诊断；正常或仅后端不支持时为空。"""
        program = self.equation_program
        if isinstance(program, Mapping) and program.get("error"):
            return (program,)
        diagnostics = getattr(program, "diagnostics", ()) or ()
        return tuple(item for item in diagnostics if _diagnostic_is_error(item))

    @property
    def has_errors(self) -> bool:
        model_errors = any(item.get("severity") == "error" for item in self.diagnostics)
        return model_errors or self.equation_status == "failed"
