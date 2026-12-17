"""Provider 基类与公共辅助。"""
from __future__ import annotations

from typing import Any, Sequence

from ..contracts import ComponentSpec, VariableSpec


class BaseCompilerProvider:
    """默认实现：不处理任何组件，便于子类只覆盖需要的钩子。"""

    name = "base"
    modes: frozenset[str] = frozenset()

    def supports(self, mode: str) -> bool:
        return mode in self.modes

    def resolve_component(self, mode: str, entity: str, kind: str) -> ComponentSpec | None:
        return None

    def build_variables(
        self,
        mode: str,
        nodes: Sequence[Any],
        edges: Sequence[Any],
        *,
        order: Sequence[str] | None = None,
        blocks: Sequence[Any] | None = None,
    ) -> tuple[VariableSpec, ...]:
        return tuple()
