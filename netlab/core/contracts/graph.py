"""节点计算上下文与回调类型：Compute 与 Model 的稳定契约。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

NodeData = dict[str, Any]
NodeInputs = dict[str, NodeData]
NodeCompute = Callable[[NodeInputs, NodeData], NodeData]
ConnectionCompute = Callable[
    ["NodeView", "NodeView", Mapping[str, Any], dict[str, Any], float], NodeData
]


@dataclass(slots=True)
class ComputeContext:
    """注册表驱动的节点计算上下文。``inputs`` 与 ``data`` 均为副本。"""

    name: str
    inputs: NodeInputs
    data: NodeData
    state: dict[str, Any]
    params: dict[str, Any]
    dt: float
    time: float
    #: R20/Q8：按目标端口分组的入边载荷（target_port → payload）。
    ports: NodeInputs = field(default_factory=dict)
