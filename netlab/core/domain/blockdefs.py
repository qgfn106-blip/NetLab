"""功能块定义（Domain）：纯数据描述，不依赖 Compute / Scene / Runtime。

从 netlab/core/model/blocks.py 抽出的稳定领域对象，供 blocks 与 compute.circuit_modules 共用，
打破 compute↔model 的模块导入环。所有校验只依赖 common.limits。
"""

from __future__ import annotations

import copy
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from ..common.limits import ConflictError, LimitError, NotFoundError, ValidationError, check_id, check_name

MAX_BLOCK_DEPTH = 6
MAX_BLOCK_NODES = 200
MAX_BLOCK_EDGES = 600
MAX_BLOCK_PORTS = 32
MAX_BLOCK_DEFS = 128


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _port_fields(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    if isinstance(value, (list, tuple)):
        result = []
        for item in value:
            text = str(item).strip()
            if text and text not in result:
                result.append(text)
        return result
    raise ValidationError("端口 fields 必须是字符串或字符串数组")


@dataclass
class PortDef:
    name: str
    direction: str
    fields: list[str] = field(default_factory=list)
    dtype: str = "signal"
    description: str = ""
    default: float = 0.0
    #: 电路模块专用：端口绑定的内部网络节点 id（R24/D51）。
    net: str = ""

    def to_payload(self) -> dict[str, Any]:
        payload = {
            "name": self.name,
            "direction": self.direction,
            "fields": list(self.fields),
            "dtype": self.dtype,
            "description": self.description,
            "default": float(self.default),
        }
        if self.net:
            payload["net"] = self.net
        return payload

    @classmethod
    def from_payload(cls, raw: Any) -> "PortDef":
        if not isinstance(raw, dict):
            raise ValidationError("端口必须是对象")
        name = check_name(raw.get("name"), "端口名称")
        direction = str(raw.get("direction", "input"))
        if direction not in ("input", "output", "inout"):
            raise ValidationError("端口方向必须是 input / output / inout")
        dtype = str(raw.get("dtype", "signal"))
        if dtype not in ("signal", "vector", "bit", "any", "electrical"):
            raise ValidationError("端口 dtype 必须是 signal/vector/bit/any/electrical")
        fields = _port_fields(raw.get("fields"))
        if not fields:
            fields = ["x", "y"] if dtype == "vector" else ["voltage"]
        return cls(
            name=name,
            direction=direction,
            fields=fields,
            dtype=dtype,
            description=str(raw.get("description", ""))[:400],
            default=float(raw.get("default", 0.0) or 0.0),
            net=str(raw.get("net") or ""),
        )


@dataclass
class BlockDef:
    id: str
    name: str
    mode: str
    description: str
    nodes: list[dict[str, Any]]
    edges: list[dict[str, Any]]
    ports: list[PortDef]
    version: int = 1
    #: 双模型（R05/D9）：默认 behavioral（不展开、保性能）；structural 才可看/改内部。
    model: str = "behavioral"
    builtin: bool = False
    created: str = field(default_factory=_now)
    modified: str = field(default_factory=_now)
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.id = check_id(self.id, "功能块 id")
        self.name = check_name(self.name, "功能块名称")
        if self.mode not in ("signal", "vector", "circuit"):
            raise ValidationError("功能块 mode 必须是 signal/vector/circuit")
        if self.model not in ("behavioral", "structural"):
            raise ValidationError("功能块 model 必须是 behavioral 或 structural")
        if not isinstance(self.nodes, list) or not isinstance(self.edges, list):
            raise ValidationError("功能块必须包含 nodes/edges 数组")
        if len(self.nodes) > MAX_BLOCK_NODES:
            raise LimitError(f"功能块节点不能超过 {MAX_BLOCK_NODES}")
        if len(self.edges) > MAX_BLOCK_EDGES:
            raise LimitError(f"功能块连接不能超过 {MAX_BLOCK_EDGES}")
        if len(self.ports) > MAX_BLOCK_PORTS:
            raise LimitError(f"功能块端口不能超过 {MAX_BLOCK_PORTS}")
        names = [port.name for port in self.ports]
        if len(set(names)) != len(names):
            raise ValidationError("功能块端口名称不能重复")
        directions = {port.direction for port in self.ports}
        if directions - {"input", "output", "inout"}:
            raise ValidationError("端口方向不合法")

    @property
    def input_ports(self) -> list[PortDef]:
        return [port for port in self.ports if port.direction == "input"]

    @property
    def output_ports(self) -> list[PortDef]:
        return [port for port in self.ports if port.direction == "output"]

    @property
    def circuit_ports(self) -> list[PortDef]:
        """电路模块端口（direction 可为 inout）。"""
        return [port for port in self.ports if port.dtype == "electrical"]

    def to_payload(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "mode": self.mode,
            "description": self.description,
            "version": int(self.version),
            "model": self.model,
            "builtin": bool(self.builtin),
            "created": self.created,
            "modified": self.modified,
            "nodes": copy.deepcopy(self.nodes),
            "edges": copy.deepcopy(self.edges),
            "ports": [port.to_payload() for port in self.ports],
            "metadata": copy.deepcopy(self.metadata),
        }

    def summary(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "mode": self.mode,
            "description": self.description,
            "version": int(self.version),
            "model": self.model,
            "builtin": bool(self.builtin),
            "node_count": len(self.nodes),
            "edge_count": len(self.edges),
            "inputs": [port.to_payload() for port in self.input_ports],
            "outputs": [port.to_payload() for port in self.output_ports],
            # R24：电路模块的端口是 inout，单列出来给前端画引脚。
            "ports": [port.to_payload() for port in self.ports],
            "metadata": copy.deepcopy(self.metadata),
        }

    @classmethod
    def from_payload(cls, raw: Any) -> "BlockDef":
        if not isinstance(raw, dict):
            raise ValidationError("功能块定义必须是对象")
        ports = [PortDef.from_payload(item) for item in raw.get("ports") or []]
        return cls(
            id=str(raw.get("id") or _new_id()),
            name=str(raw.get("name") or "功能块"),
            mode=str(raw.get("mode") or "signal"),
            description=str(raw.get("description") or "")[:400],
            nodes=copy.deepcopy(raw.get("nodes") or []),
            edges=copy.deepcopy(raw.get("edges") or []),
            ports=ports,
            version=int(raw.get("version") or 1),
            model=str(raw.get("model") or "behavioral"),
            builtin=bool(raw.get("builtin", False)),
            created=str(raw.get("created") or _now()),
            modified=str(raw.get("modified") or _now()),
            metadata=copy.deepcopy(raw.get("metadata") or {}),
        )


class BlockStore:
    def __init__(self) -> None:
        self.defs: dict[str, BlockDef] = {}

    def add(self, block: BlockDef, *, replace: bool = False) -> BlockDef:
        if block.id in self.defs and not replace:
            raise ConflictError(f"功能块 id {block.id!r} 已存在")
        if len(self.defs) >= MAX_BLOCK_DEFS and block.id not in self.defs:
            raise LimitError(f"功能块数量不能超过 {MAX_BLOCK_DEFS}")
        for other in block.nodes:
            if other.get("kind") == "block":
                params = other.get("params") or {}
                if str(params.get("block_id")) == block.id:
                    raise ValidationError("功能块不能直接包含自身")
        self.defs[block.id] = block
        return block

    def get(self, block_id: str) -> BlockDef | None:
        return self.defs.get(block_id)

    def require(self, block_id: str) -> BlockDef:
        block = self.get(block_id)
        if block is None:
            raise NotFoundError(f"功能块 {block_id!r} 不存在")
        return block

    def remove(self, block_id: str) -> BlockDef:
        block = self.require(block_id)
        if block.builtin:
            raise ValidationError("内置功能块不能删除")
        del self.defs[block_id]
        return block

    def export_user(self) -> list[dict[str, Any]]:
        return [block.to_payload() for block in self.defs.values() if not block.builtin]

    def all_summaries(self) -> list[dict[str, Any]]:
        return [block.summary() for block in self.defs.values()]

    def check_cycles(self) -> None:
        visiting: set[str] = set()
        done: set[str] = set()

        def visit(block_id: str, path: list[str]) -> None:
            if block_id in done:
                return
            if block_id in visiting:
                chain = " → ".join(path + [block_id])
                raise ValidationError(f"功能块存在循环引用：{chain}")
            block = self.defs.get(block_id)
            if block is None:
                return
            visiting.add(block_id)
            for node in block.nodes:
                if node.get("kind") == "block":
                    child = str((node.get("params") or {}).get("block_id") or "")
                    if child:
                        visit(child, path + [block_id])
            visiting.discard(block_id)
            done.add(block_id)

        for block_id in self.defs:
            visit(block_id, [])

    def load_payloads(self, items: Any, *, replace: bool = False) -> None:
        if items is None:
            return
        if not isinstance(items, list):
            raise ValidationError("blocks 必须是数组")
        for item in items:
            block = BlockDef.from_payload(item)
            self.add(block, replace=replace)
        self.check_cycles()



def validate_block_structure(block: BlockDef) -> None:
    """基本结构检查：节点 id 唯一、连接端点存在、不可自引用。"""
    ids: set[str] = set()
    for index, node in enumerate(block.nodes):
        if not isinstance(node, dict):
            raise ValidationError(f"第 {index + 1} 个内部节点必须是对象")
        node_id = str(node.get("id") or "")
        if not node_id:
            raise ValidationError(f"第 {index + 1} 个内部节点缺少 id")
        if node_id in ids:
            raise ValidationError(f"功能块内部节点 id 重复：{node_id}")
        ids.add(node_id)
        if node.get("kind") == "block":
            child = str((node.get("params") or {}).get("block_id") or "")
            if child == block.id:
                raise ValidationError("功能块不能直接包含自身")
    for index, edge in enumerate(block.edges):
        if not isinstance(edge, dict):
            raise ValidationError(f"第 {index + 1} 条内部连接必须是对象")
        if edge.get("source") not in ids or edge.get("target") not in ids:
            raise ValidationError(f"第 {index + 1} 条内部连接的端点不存在")
