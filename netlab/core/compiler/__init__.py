"""Compiler 边界：Model → CompiledModel 的唯一入口与 Provider 体系。

本包的 `__init__` 只导出与 Compute 无关的静态契约；`ModelCompiler` 采用
惰性导出，保证 `import netlab.core.compiler.compiled_model` 不会捎带加载
Compute 实现（A04/G3）。
"""
from .compiled_model import COMPILER_VERSION, CompiledModel, topological_order
from .contracts import (
    ComponentDescriptor,
    ComponentSpec,
    CompilerProvider,
    ProviderRegistry,
    VariableDescriptor,
    VariableSpec,
)

__all__ = [
    "COMPILER_VERSION",
    "CompiledModel",
    "ComponentDescriptor",
    "ComponentSpec",
    "CompilerProvider",
    "ModelCompiler",
    "ProviderRegistry",
    "VariableDescriptor",
    "VariableSpec",
    "compile_model",
    "topological_order",
]


def __getattr__(name: str):
    if name in {"ModelCompiler", "compile_model"}:
        from .compiler import ModelCompiler, compile_model

        return {"ModelCompiler": ModelCompiler, "compile_model": compile_model}[name]
    raise AttributeError(name)
