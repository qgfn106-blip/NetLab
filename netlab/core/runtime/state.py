"""RuntimeState —— Runtime 的私有运行态容器（纯数据，不依赖 Scene）。

设计目标（A02/G4）：
- Runtime 从 CompiledModel 的执行载荷直接构造运行态，不再创建 Scene；
- 容器只提供 engine 所需的 duck-typed 字段（nodes/edges/clock/blocks/...）；
- 不持有编辑器文档、ProjectDocument 或任何 UI 状态。
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Mapping

from ..common.clock import SimClock
from ..domain.blockdefs import BlockStore


def _freeze_first(value: Any, default: Any) -> Any:
    return copy.deepcopy(default if value is None else value)


@dataclass
class RuntimeNodeRecord:
    """Runtime 私有节点记录：只保留求解与状态同步所需字段。"""

    id: str
    name: str
    kind: str
    params: dict[str, Any] = field(default_factory=dict)
    data: dict[str, Any] = field(default_factory=dict)
    state: dict[str, Any] = field(default_factory=dict)
    inputs: dict[str, dict[str, Any]] = field(default_factory=dict)

    def snapshot(self, *, include_state: bool = True) -> dict[str, Any]:
        item = {
            "id": self.id, "name": self.name, "kind": self.kind,
            "params": copy.deepcopy(self.params), "data": copy.deepcopy(self.data),
        }
        if include_state:
            item["state"] = copy.deepcopy(self.state)
            item["inputs"] = copy.deepcopy(self.inputs)
        return item


@dataclass
class RuntimeEdgeRecord:
    """Runtime 私有边记录：只保留拓扑、求解参数与运行状态。"""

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
    source_pin: str = ""
    target_pin: str = ""
    source_port: str = ""
    target_port: str = ""

    def snapshot(self, *, include_state: bool = True) -> dict[str, Any]:
        item = {
            "id": self.id, "name": self.name, "source": self.source,
            "target": self.target, "kind": self.kind,
            "source_pin": self.source_pin, "target_pin": self.target_pin,
            "source_port": self.source_port, "target_port": self.target_port,
            "params": copy.deepcopy(self.params), "delay": self.delay,
            "auto_delay": self.auto_delay, "enabled": self.enabled,
        }
        if include_state:
            item["state"] = copy.deepcopy(self.state)
        return item


def _runtime_node_payload(record: RuntimeNodeRecord, *, include_state: bool) -> dict[str, Any]:
    return record.snapshot(include_state=include_state)


def _runtime_edge_payload(record: RuntimeEdgeRecord, *, include_state: bool) -> dict[str, Any]:
    return record.snapshot(include_state=include_state)


class RuntimeState:
    """一次 Runtime 实例私有的运行态数据容器。"""

    def __init__(self, mode: str = "signal") -> None:
        self.mode = str(mode)
        self.integration = "trapezoidal"
        self.solve_algebraic = False
        self.solver_options: Any = None
        self.clock = SimClock()
        self.nodes: dict[str, RuntimeNodeRecord] = {}
        self.edges: dict[str, RuntimeEdgeRecord] = {}
        self.blocks = BlockStore()
        self.block_instances: dict[str, Any] = {}
        self.block_depth = 0
        self.revision = 0
        self.last_step_ms = 0.0

    # ---- 构造 -------------------------------------------------------------
    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> "RuntimeState":
        """从 CompiledModel.execution_payload() 构造；载荷已由 Model 归一化。"""
        if not isinstance(payload, Mapping):
            raise TypeError("execution_payload 必须是映射")
        state = cls(str(payload.get("mode", "signal")))
        integration = payload.get("integration", "trapezoidal")
        state.integration = str(integration or "trapezoidal")
        state.solve_algebraic = bool(payload.get("solve_algebraic", False))
        blocks = payload.get("blocks")
        if blocks:
            state.blocks.load_payloads(list(blocks))

        for raw in payload.get("nodes") or []:
            node_id = str(raw.get("id", ""))
            if not node_id:
                continue
            state.nodes[node_id] = RuntimeNodeRecord(
                id=node_id,
                name=str(raw.get("name", node_id) or node_id),
                kind=str(raw.get("kind", "")),
                params=copy.deepcopy(raw.get("params") or {}),
                data=copy.deepcopy(raw.get("data") or {}),
                state=copy.deepcopy(raw.get("state") or {}),
                inputs=copy.deepcopy(raw.get("inputs") or {}),
            )
        for raw in payload.get("edges") or []:
            edge_id = str(raw.get("id", ""))
            if not edge_id:
                continue
            state.edges[edge_id] = RuntimeEdgeRecord(
                id=edge_id,
                name=str(raw.get("name", edge_id) or edge_id),
                source=str(raw.get("source", "")),
                target=str(raw.get("target", "")),
                kind=str(raw.get("kind", "")),
                params=copy.deepcopy(raw.get("params") or {}),
                state=copy.deepcopy(raw.get("state") or {}),
                delay=float(raw.get("delay", 0.0) or 0.0),
                auto_delay=bool(raw.get("auto_delay", False)),
                enabled=bool(raw.get("enabled", True)),
                source_pin=raw.get("source_pin"),
                target_pin=raw.get("target_pin"),
                source_port=raw.get("source_port"),
                target_port=raw.get("target_port"),
            )
        return state

    # ---- 兼容读取 ---------------------------------------------------------
    def to_payload(
        self,
        *,
        include_state: bool = False,
        include_all_blocks: bool = False,
    ) -> dict[str, Any]:
        """导出纯运行态载荷；不包含任何编辑器布局/外观字段。"""
        return {
            "mode": self.mode,
            "integration": self.integration,
            "solve_algebraic": bool(self.solve_algebraic),
            "nodes": [
                _runtime_node_payload(record, include_state=include_state)
                for record in self.nodes.values()
            ],
            "edges": [
                _runtime_edge_payload(record, include_state=include_state)
                for record in self.edges.values()
            ],
            "blocks": (
                [block.to_payload() for block in self.blocks.defs.values()]
                if include_all_blocks
                else self.blocks.export_user()
            ),
        }

    # ---- 生命周期 ---------------------------------------------------------
    def reset(self) -> None:
        self.clock.reset()
        for record in self.nodes.values():
            record.state = {}
            record.inputs = {}
        for record in self.edges.values():
            record.state = {}
        self.block_instances = {}
        self.revision += 1
