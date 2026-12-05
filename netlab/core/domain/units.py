"""单位与量纲：Domain 只保存 SI 数值 + 显示单位元数据。"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class UnitSpec:
    symbol: str
    dimension: str
    scale: float = 1.0

    def to_si(self, value: float) -> float:
        return float(value) * self.scale

    def from_si(self, value: float) -> float:
        return float(value) / self.scale


UNITS: dict[str, UnitSpec] = {
    "V": UnitSpec("V", "voltage"),
    "A": UnitSpec("A", "current"),
    "ohm": UnitSpec("Ω", "resistance"),
    "F": UnitSpec("F", "capacitance"),
    "H": UnitSpec("H", "inductance"),
    "s": UnitSpec("s", "time"),
    "Hz": UnitSpec("Hz", "frequency"),
    "rad/s": UnitSpec("rad/s", "angular_frequency"),
    "N": UnitSpec("N", "force"),
    "m": UnitSpec("m", "length"),
    "m/s": UnitSpec("m/s", "velocity"),
    "kg": UnitSpec("kg", "mass"),
}


def describe_unit(symbol: str) -> UnitSpec:
    try:
        return UNITS[symbol]
    except KeyError as exc:
        raise KeyError("未知单位: " + symbol) from exc
