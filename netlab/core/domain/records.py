"""纯数据记录：节点/连接的唯一领域表示（无引擎、无运行态）。"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any


@dataclass
class NodeRecord:
    id: str
    name: str
    kind: str
    params: dict[str, Any] = field(default_factory=dict)
    data: dict[str, Any] = field(default_factory=dict)
    state: dict[str, Any] = field(default_factory=dict)
    inputs: dict[str, dict[str, Any]] = field(default_factory=dict)
    position: dict[str, float] = field(default_factory=lambda: {"x": 0.0, "y": 0.0})
    size: dict[str, float] = field(default_factory=dict)
    appearance: dict[str, Any] = field(default_factory=dict)

    def snapshot(self, *, include_state: bool = True) -> dict[str, Any]:
        item = {
            "id": self.id, "name": self.name, "kind": self.kind,
            "params": copy.deepcopy(self.params), "data": copy.deepcopy(self.data),
            "position": dict(self.position), "size": dict(self.size),
        }
        if self.appearance:
            item["appearance"] = copy.deepcopy(self.appearance)
        if include_state:
            item["state"] = copy.deepcopy(self.state)
            item["inputs"] = copy.deepcopy(self.inputs)
        return item


@dataclass
class EdgeRecord:
    id: str
    name: str
    source: str
    target: str
    kind: str
    params: dict[str, Any] = field(default_factory=dict)
    state: dict[str, Any] = field(default_factory=dict)
    delay: bool = False
    auto_delay: bool = False
    enabled: bool = True
    route: str = "auto"
    waypoints: list[dict[str, float]] = field(default_factory=list)
    anchors: dict[str, str] = field(default_factory=dict)
    layout: dict[str, Any] = field(default_factory=dict)
    source_pin: str = ""
    target_pin: str = ""
    source_port: str = ""
    target_port: str = ""
    appearance: dict[str, Any] = field(default_factory=dict)

    def snapshot(self, *, include_state: bool = True) -> dict[str, Any]:
        item = {
            "id": self.id, "name": self.name, "source": self.source, "target": self.target,
            "kind": self.kind, "source_pin": self.source_pin, "target_pin": self.target_pin,
            "source_port": self.source_port, "target_port": self.target_port,
            "params": copy.deepcopy(self.params), "delay": self.delay,
            "auto_delay": self.auto_delay, "enabled": self.enabled, "route": self.route,
            "waypoints": [dict(item) for item in self.waypoints],
            "anchors": dict(self.anchors), "layout": dict(self.layout),
        }
        if self.appearance:
            item["appearance"] = copy.deepcopy(self.appearance)
        if include_state:
            item["state"] = copy.deepcopy(self.state)
        return item
