"""Signal/Vector Provider：计算算子与方法目录适配。"""
from __future__ import annotations

from typing import Any, Sequence

from ...compute.computes import get_compute_spec
from ...compute.methods import get_method_spec
from ...common.limits import ComputeError
from ..contracts import ComponentSpec, VariableSpec
from .base import BaseCompilerProvider


class SignalCompilerProvider(BaseCompilerProvider):
    name = "signal"
    modes = frozenset({"signal"})

    def resolve_component(self, mode: str, entity: str, kind: str) -> ComponentSpec | None:
        if entity == "node":
            try:
                spec = get_compute_spec(kind)
            except ComputeError:
                return None
            return ComponentSpec("compute", str(getattr(spec, "label", kind)))
        try:
            spec = get_method_spec(kind)
        except ComputeError:
            return None
        return ComponentSpec("method", str(getattr(spec, "label", kind)))

    def build_variables(
        self,
        mode: str,
        nodes: Sequence[Any],
        edges: Sequence[Any],
        *,
        order: Sequence[str] | None = None,
        blocks: Sequence[Any] | None = None,
    ) -> tuple[VariableSpec, ...]:
        node_index = {str(node.id): node for node in nodes}
        sequence = tuple(order) if order is not None else tuple(str(node.id) for node in nodes)
        variables: list[VariableSpec] = []
        for node_id in sequence:
            node = node_index.get(str(node_id))
            if node is None:
                continue
            variables.append(
                VariableSpec(str(node.name or node.id), "signal", str(node.id), str(node.kind))
            )
        return tuple(variables)
