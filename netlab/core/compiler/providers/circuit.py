"""Circuit Provider：电路元件目录与 MNA 自由度布局适配。

这是 CompiledModel 与具体电路目录之间唯一的桥。Compiler 不再直接 import
compute.circuit；需要新增电路元件时只改这里。
"""
from __future__ import annotations

from typing import Any, Sequence

from ...compute.circuit.catalog import ELEMENT_SPECS
from ...compute.circuit.descriptor import BRIDGE_VSOURCE_KINDS
from ...domain.circuit_lowering import lower_circuit_model
from ..contracts import ComponentSpec, VariableSpec
from .base import BaseCompilerProvider


class CircuitCompilerProvider(BaseCompilerProvider):
    name = "circuit"
    modes = frozenset({"circuit"})

    def resolve_component(self, mode: str, entity: str, kind: str) -> ComponentSpec | None:
        if entity == "node":
            # 电路节点不是计算元件：它是 MNA 自由度载体（ground 除外）。
            return ComponentSpec("node", "电气节点" if kind != "ground" else "地")
        spec = ELEMENT_SPECS.get(kind)
        if spec is None:
            return None
        return ComponentSpec("element", str(getattr(spec, "label", kind)))

    def build_variables(
        self,
        mode: str,
        nodes: Sequence[Any],
        edges: Sequence[Any],
        *,
        order: Sequence[str] | None = None,
        blocks: Sequence[Any] | None = None,
    ) -> tuple[VariableSpec, ...]:
        lowered = lower_circuit_model(nodes, edges, blocks or ())
        variables: list[VariableSpec] = []
        for node in sorted(lowered.nodes, key=lambda item: item.id):
            if node.ground:
                continue
            variables.append(VariableSpec(f"V({node.id})", "voltage", node.id, "node"))
        # 与 DescriptorIndex 的未知量顺序保持一致：电感、电压源、VCVS、运放
        # 各自按元件列表顺序追加支路电流。
        branch_kind_groups = (
            frozenset({"inductor"}),
            frozenset({"vsource"}) | BRIDGE_VSOURCE_KINDS,
            frozenset({"vcvs"}),
            frozenset({"opamp", "comparator"}),
        )
        for branch_kinds in branch_kind_groups:
            for edge in lowered.elements:
                if edge.kind in branch_kinds:
                    variables.append(VariableSpec(f"I({edge.id})", "current", edge.id, edge.kind))
        return tuple(variables)
