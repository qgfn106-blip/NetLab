"""RuntimeState —— Runtime 的私有运行态容器（纯数据，不依赖 Scene）。

设计目标（A02/G4）：
- Runtime 从 CompiledModel 的执行载荷直接构造运行态，不再创建 Scene；
- 容器只提供 engine 所需的 duck-typed 字段（nodes/edges/clock/blocks/...）；
- 不持有编辑器文档、ProjectDocument 或任何 UI 状态。
"""

from __future__ import annotations

import copy
from typing import Any, Mapping

from ..common.clock import SimClock
from ..domain.blockdefs import BlockStore
from ..domain.records import EdgeRecord, NodeRecord


def _freeze_first(value: Any, default: Any) -> Any:
    return copy.deepcopy(default if value is None else value)


class RuntimeState:
    """一次 Runtime 实例私有的运行态数据容器。"""

    def __init__(self, mode: str = "signal") -> None:
        self.mode = str(mode)
        self.integration = "trapezoidal"
        self.solve_algebraic = False
        self.solver_options: Any = None
        self.clock = SimClock()
        self.nodes: dict[str, NodeRecord] = {}
        self.edges: dict[str, EdgeRecord] = {}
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
            state.nodes[node_id] = NodeRecord(
                id=node_id,
                name=str(raw.get("name", node_id) or node_id),
                kind=str(raw.get("kind", "")),
                params=copy.deepcopy(raw.get("params") or {}),
                data=copy.deepcopy(raw.get("data") or {}),
                state=copy.deepcopy(raw.get("state") or {}),
                inputs=copy.deepcopy(raw.get("inputs") or {}),
                position=dict(raw.get("position") or {"x": 0.0, "y": 0.0}),
                size=dict(raw.get("size") or {}),
                appearance=copy.deepcopy(raw.get("appearance") or {}),
            )
        for raw in payload.get("edges") or []:
            edge_id = str(raw.get("id", ""))
            if not edge_id:
                continue
            state.edges[edge_id] = EdgeRecord(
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
                route=str(raw.get("route", "auto") or "auto"),
                waypoints=copy.deepcopy(raw.get("waypoints") or []),
                anchors=copy.deepcopy(raw.get("anchors") or {}),
                layout=copy.deepcopy(raw.get("layout") or {}),
                source_pin=raw.get("source_pin"),
                target_pin=raw.get("target_pin"),
                source_port=raw.get("source_port"),
                target_port=raw.get("target_port"),
                appearance=copy.deepcopy(raw.get("appearance") or {}),
            )
        return state

    # ---- 兼容读取 ---------------------------------------------------------
    def to_payload(
        self,
        *,
        include_state: bool = False,
        authored_data: bool = False,
        include_all_blocks: bool = False,
    ) -> dict[str, Any]:
        """只读导出当前运行态载荷（兼容旧的 Runtime.scene 读取路径）。"""
        del authored_data  # 运行态容器没有建模初值缓存；调用方应读取 Project 文档。
        return {
            "mode": self.mode,
            "integration": self.integration,
            "solve_algebraic": bool(self.solve_algebraic),
            "nodes": [record.snapshot(include_state=include_state) for record in self.nodes.values()],
            "edges": [record.snapshot(include_state=include_state) for record in self.edges.values()],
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
