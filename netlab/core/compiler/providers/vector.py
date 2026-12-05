"""Vector Provider：向量/矩阵算子的专用注册点。

当前复用 Signal 目录，但保留独立 Provider 名称与注册入口，避免未来向量
算子扩展时把条件分支塞回 Compiler 主体。
"""
from __future__ import annotations

from .signal import SignalCompilerProvider


class VectorCompilerProvider(SignalCompilerProvider):
    name = "vector"
    modes = frozenset({"vector"})
