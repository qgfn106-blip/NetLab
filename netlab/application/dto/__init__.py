"""应用层 DTO：只做跨界面数据传输，不暴露领域内部对象。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ProjectDTO:
    name: str
    version: int = 8
    networks: tuple[str, ...] = ()
    resources: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RuntimeStatusDTO:
    runtime_id: str
    mode: str
    time: float
    running: bool
    generation: int = 0