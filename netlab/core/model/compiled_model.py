"""兼容入口：CompiledModel 已迁移到 netlab.core.compiler.compiled_model。

本模块只做 re-export，保留旧导入路径；新代码必须从 compiler 包导入。
"""
from __future__ import annotations

import warnings

from ..compiler.compiled_model import COMPILER_VERSION, CompiledModel, topological_order
from ..compiler.contracts import ComponentDescriptor, VariableDescriptor
from ..compatibility.scene_adapter import scene_initial_state as _scene_initial_state


def compile_model(model, *, solver_options=None):
    """兼容旧函数：委托给唯一入口 ModelCompiler。"""
    warnings.warn(
        "netlab.core.model.compiled_model.compile_model 已弃用，请使用 netlab.core.compiler.compiler.ModelCompiler",
        DeprecationWarning,
        stacklevel=2,
    )
    from ..compiler.compiler import ModelCompiler

    return ModelCompiler().compile(model, solver_options=solver_options)


__all__ = [
    "COMPILER_VERSION",
    "CompiledModel",
    "ComponentDescriptor",
    "VariableDescriptor",
    "compile_model",
    "topological_order",
]
