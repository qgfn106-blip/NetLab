"""端口类型契约（P2-B B1/B2：纯数据契约 + 纯函数，不接线）。

依据审批 m06270：PortType 最小集 scalar/complex/vector2/electrical/power；
unit/dimension 仅提示、不参与硬校验；PortDesc 暂不写入 NodeDesc；不改 ports.py 现有语义。

阶段 10（P2 Core Model V2 + Typed Port）在保持上述最小集不变的前提下，
以独立 PHYSICAL_QUANTITIES 表表达 voltage/current/force/velocity 四类物理量，
并给 PortDesc 增加可选的 quantity 元数据；它不是 PORT_TYPES 的替代品，
未知 quantity 不拒绝，只在连接时作为提示，避免破坏既有端口类型测试与旧工程。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

PORT_TYPES: tuple[str, ...] = (
    "scalar",
    "complex",
    "vector2",
    "electrical",
    "power",
)

# 仅「可提升兼容」的裸类型对（其余不同类型一律不兼容；electrical/power 只与自身兼容）。
_PROMOTABLE: frozenset[frozenset[str]] = frozenset(
    {
        frozenset({"scalar", "complex"}),
        frozenset({"scalar", "electrical"}),
    }
)


@dataclass(frozen=True)
class PhysicalQuantity:
    """带 7 元量纲的物理量元数据（[L, M, T, I, Θ, N, J]）。"""

    name: str
    domain: str
    unit: str
    dimension: tuple[int, ...]
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "domain": self.domain,
            "unit": self.unit,
            "dimension": list(self.dimension),
            "description": self.description,
        }


# TYPED_PORT_SYSTEM.md §2 的最小四物理量；量纲顺序 [L, M, T, I, Θ, N, J]。
PHYSICAL_QUANTITIES: dict[str, PhysicalQuantity] = {
    "voltage": PhysicalQuantity(
        "voltage", "circuit", "V", (2, 1, -3, -1, 0, 0, 0), "电压"
    ),
    "current": PhysicalQuantity(
        "current", "circuit", "A", (0, 0, 0, 1, 0, 0, 0), "电流"
    ),
    "force": PhysicalQuantity(
        "force", "mechanical", "N", (1, 1, -2, 0, 0, 0, 0), "力"
    ),
    "velocity": PhysicalQuantity(
        "velocity", "mechanical", "m/s", (1, 0, -1, 0, 0, 0, 0), "速度"
    ),
}
PHYSICAL_QUANTITY_NAMES: tuple[str, ...] = tuple(PHYSICAL_QUANTITIES)


def physical_quantity(name: str) -> PhysicalQuantity | None:
    """按名称取物理量元数据；未知名称返回 None（保持开放，不硬拒绝）。"""
    return PHYSICAL_QUANTITIES.get(str(name))


def quantity_dimension(name: str) -> tuple[int, ...] | None:
    item = physical_quantity(name)
    return item.dimension if item is not None else None


@dataclass(frozen=True)
class PortDesc:
    """类型化端口描述：在 PortSpec/PinSpec 之上补充类型/单位/量纲（单位量纲仅提示）。"""

    name: str
    type: str
    role: str = ""
    direction: str = "input"
    unit: str = ""
    dimension: str = ""
    required: bool = False
    order: int = 0
    #: 可选物理量名（voltage/current/force/velocity 等）；空串表示未声明。
    quantity: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "type": self.type,
            "role": self.role,
            "direction": self.direction,
            "unit": self.unit,
            "dimension": self.dimension,
            "required": self.required,
            "order": self.order,
            "quantity": self.quantity,
        }


def from_spec(
    spec: Any,
    type_: str,
    *,
    unit: str = "",
    dimension: str = "",
    direction: str | None = None,
    quantity: str = "",
) -> PortDesc:
    """从 PortSpec/PinSpec 派生 PortDesc，保留 name/role/order/required。"""
    role = str(getattr(spec, "role", "input"))
    quantity_name = str(quantity or "")
    quantity_meta = physical_quantity(quantity_name)
    return PortDesc(
        name=str(getattr(spec, "name")),
        type=str(type_),
        role=role,
        direction=str(direction) if direction is not None else role,
        unit=str(unit) or (quantity_meta.unit if quantity_meta else ""),
        dimension=str(dimension) or (
            " ".join(str(x) for x in quantity_meta.dimension) if quantity_meta else ""
        ),
        required=bool(getattr(spec, "required", False)),
        order=int(getattr(spec, "order", 0)),
        quantity=quantity_name,
    )


def can_connect(a: PortDesc, b: PortDesc) -> tuple[bool, str]:
    """判断两个端口能否连接；返回 (ok, 说明)。纯函数，不接入引擎。

    * 未知类型 → 拒绝；两输出或两输入 → 拒绝；类型不兼容 → 拒绝。
    * 同类型但量纲不同 → 允许，但 reason 标注「量纲（仅提示）」，不硬校验。
    * 两侧都声明了 quantity 且不同 → 允许（与量纲提示同级的提示，不硬校验）；
      同 quantity 则补一条方向性说明。
    """
    if a.type not in PORT_TYPES:
        return False, f"未知端口类型：{a.type!r}"
    if b.type not in PORT_TYPES:
        return False, f"未知端口类型：{b.type!r}"
    if a.direction == "output" and b.direction == "output":
        return False, "两个输出端口不能直连"
    if a.direction == "input" and b.direction == "input":
        return False, "两个输入端口不能直连"
    if a.type != b.type and frozenset({a.type, b.type}) not in _PROMOTABLE:
        return False, f"类型不兼容：{a.type} ↔ {b.type}"
    if a.quantity and b.quantity and a.quantity != b.quantity:
        return True, f"物理量不同（仅提示）：{a.quantity} ↔ {b.quantity}"
    if a.dimension and b.dimension and a.dimension != b.dimension:
        return True, f"量纲不同（仅提示）：{a.dimension} ↔ {b.dimension}"
    return True, "兼容"
