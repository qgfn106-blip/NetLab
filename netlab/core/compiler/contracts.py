"""Compiler 公共契约：组件执行描述、变量布局与 Provider 协议。

Compiler 是 Model 与 Runtime 之间唯一的编译边界。Provider 负责把具体的
组件目录（电路元件、信号算子、向量算子）映射为执行描述；CompiledModel
本身不导入任何 Compute 实现。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, Sequence, runtime_checkable


@dataclass(frozen=True)
class ComponentDescriptor:
    """单个节点/边的执行描述（编译期快照）。"""

    entity: str
    id: str
    kind: str
    executor: str
    label: str
    params_digest: str
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()


@dataclass(frozen=True)
class VariableDescriptor:
    """自由度布局中的单个变量。"""

    name: str
    kind: str
    owner_id: str
    owner_kind: str


@dataclass(frozen=True)
class ComponentSpec:
    """Provider 解析出的组件执行规格。"""

    executor: str
    label: str
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()


@dataclass(frozen=True)
class VariableSpec:
    """Provider 生成的自由度规格（不含 CompiledModel 类型依赖）。"""

    name: str
    kind: str
    owner_id: str
    owner_kind: str


@runtime_checkable
class CompilerProvider(Protocol):
    """组件目录提供者：Compiler 只依赖本协议，不依赖具体目录实现。"""

    name: str
    modes: frozenset[str]

    def supports(self, mode: str) -> bool:
        ...

    def resolve_component(self, mode: str, entity: str, kind: str) -> ComponentSpec | None:
        ...

    def build_variables(
        self,
        mode: str,
        nodes: Sequence[Any],
        edges: Sequence[Any],
        *,
        order: Sequence[str] | None = None,
        blocks: Sequence[Any] | None = None,
    ) -> tuple[VariableSpec, ...]:
        ...


class ProviderRegistry:
    """按模式选择 Provider；未知组件显式回退 plugin，绝不静默执行。"""

    def __init__(self, providers: Sequence[CompilerProvider] | None = None) -> None:
        # 默认 Provider 由 ModelCompiler 注入，避免 contracts 与 providers 形成导入环。
        self._providers = tuple(providers or ())
        self._by_mode: dict[str, CompilerProvider] = {}
        for provider in self._providers:
            for mode in provider.modes:
                self._by_mode.setdefault(mode, provider)

    @property
    def providers(self) -> tuple[CompilerProvider, ...]:
        return self._providers

    def provider_for(self, mode: str) -> CompilerProvider | None:
        return self._by_mode.get(mode)

    def resolve_component(self, mode: str, entity: str, kind: str) -> ComponentSpec:
        provider = self.provider_for(mode)
        if provider is not None:
            spec = provider.resolve_component(mode, entity, kind)
            if spec is not None:
                return spec
        return ComponentSpec("plugin", kind)

    def build_variables(
        self,
        mode: str,
        nodes: Sequence[Any],
        edges: Sequence[Any],
        *,
        order: Sequence[str] | None = None,
        blocks: Sequence[Any] | None = None,
    ) -> tuple[VariableSpec, ...]:
        provider = self.provider_for(mode)
        if provider is None:
            return tuple()
        return tuple(provider.build_variables(mode, nodes, edges, order=order, blocks=blocks))
