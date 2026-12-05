"""Compiler Provider 注册表。

具体 Provider 在 default_providers() 内延迟导入，确保 import scene 不会
把电路/信号 Compute 实现拖进冷启动。
"""
from __future__ import annotations

from typing import Any

from ..contracts import CompilerProvider


def default_providers() -> tuple[CompilerProvider, ...]:
    from .circuit import CircuitCompilerProvider
    from .signal import SignalCompilerProvider
    from .vector import VectorCompilerProvider

    return (
        CircuitCompilerProvider(),
        SignalCompilerProvider(),
        VectorCompilerProvider(),
    )


def __getattr__(name: str) -> Any:
    if name == "BaseCompilerProvider":
        from .base import BaseCompilerProvider

        return BaseCompilerProvider
    if name == "CircuitCompilerProvider":
        from .circuit import CircuitCompilerProvider

        return CircuitCompilerProvider
    if name == "SignalCompilerProvider":
        from .signal import SignalCompilerProvider

        return SignalCompilerProvider
    if name == "VectorCompilerProvider":
        from .vector import VectorCompilerProvider

        return VectorCompilerProvider
    raise AttributeError(name)


__all__ = [
    "BaseCompilerProvider",
    "CircuitCompilerProvider",
    "SignalCompilerProvider",
    "VectorCompilerProvider",
    "default_providers",
]
