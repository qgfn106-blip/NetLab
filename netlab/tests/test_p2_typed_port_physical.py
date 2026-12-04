"""阶段 10（P2 Typed Port）：四类物理量与机械域端口的最小契约测试。"""
from __future__ import annotations

from dataclasses import dataclass

from netlab.core.model.port_types import (
    PHYSICAL_QUANTITIES,
    PORT_TYPES,
    PortDesc,
    can_connect,
    from_spec,
    quantity_dimension,
)


def test_physical_quantities_cover_voltage_current_force_velocity() -> None:
    assert set(PHYSICAL_QUANTITIES) == {"voltage", "current", "force", "velocity"}
    assert quantity_dimension("voltage") == (2, 1, -3, -1, 0, 0, 0)
    assert quantity_dimension("current") == (0, 0, 0, 1, 0, 0, 0)
    assert quantity_dimension("force") == (1, 1, -2, 0, 0, 0, 0)
    assert quantity_dimension("velocity") == (1, 0, -1, 0, 0, 0, 0)
    # 新增物理量表不改变既有 PORT_TYPES 最小集，旧契约测试继续有效。
    assert set(PORT_TYPES) == {"scalar", "complex", "vector2", "electrical", "power"}


def test_port_desc_quantity_roundtrip() -> None:
    port = PortDesc("F", "scalar", direction="output", quantity="force", unit="N")
    assert port.to_dict()["quantity"] == "force"
    assert port.to_dict()["unit"] == "N"


@dataclass
class _Pin:
    name: str
    role: str = "input"
    required: bool = False
    order: int = 0


def test_from_spec_fills_quantity_unit_and_dimension() -> None:
    port = from_spec(_Pin("V+"), "scalar", quantity="voltage")
    assert port.quantity == "voltage"
    assert port.unit == "V"
    assert port.dimension == "2 1 -3 -1 0 0 0"


def test_mechanical_ports_connect_and_mismatch_is_soft_hint() -> None:
    force_out = PortDesc("F_out", "scalar", direction="output", quantity="force")
    force_in = PortDesc("F_in", "scalar", direction="input", quantity="force")
    velocity_in = PortDesc("v_in", "scalar", direction="input", quantity="velocity")
    ok, reason = can_connect(force_out, force_in)
    assert ok and reason == "兼容"
    ok, reason = can_connect(force_out, velocity_in)
    assert ok and "物理量不同（仅提示）" in reason
    # 既有类型硬约束仍然生效。
    bad, reason = can_connect(PortDesc("x", "complex", direction="output"), PortDesc("y", "vector2", direction="input"))
    assert not bad and "类型不兼容" in reason
