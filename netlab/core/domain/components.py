"""组件领域元数据：kind 的物理角色由 Domain 声明，执行器由 Compute 声明。"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ComponentKind:
    kind: str
    domain: str
    label: str
    terminals: int = 0
    dynamic: bool = False


COMPONENT_KINDS: dict[str, ComponentKind] = {
    "resistor": ComponentKind("resistor", "electrical", "电阻", 2),
    "capacitor": ComponentKind("capacitor", "electrical", "电容", 2, dynamic=True),
    "inductor": ComponentKind("inductor", "electrical", "电感", 2, dynamic=True),
    "vsource": ComponentKind("vsource", "electrical", "电压源", 2),
    "isource": ComponentKind("isource", "electrical", "电流源", 2),
    "ground": ComponentKind("ground", "electrical", "地", 1),
}


def component_kind(kind: str) -> ComponentKind | None:
    return COMPONENT_KINDS.get(kind)
