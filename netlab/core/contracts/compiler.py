"""Compiler 的唯一入口与编译产物契约。"""
from __future__ import annotations

from typing import Any, Mapping, Protocol, runtime_checkable


@runtime_checkable
class CompiledModelLike(Protocol):
    mode: str
    compiler_version: str
    model_fingerprint: str
    fingerprint: str
    diagnostics: Any
    equation_program: Any

    def manifest(self) -> Mapping[str, Any]: ...
    def execution_payload(self) -> Mapping[str, Any]: ...
    def create_runtime(self, *args: Any, **kwargs: Any) -> Any: ...


class ModelCompilerLike(Protocol):
    def compile(self, model: Any, **kwargs: Any) -> CompiledModelLike: ...
