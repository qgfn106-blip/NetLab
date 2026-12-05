"""端口契约兼容导入面：实现已迁移到 :mod:`netlab.core.domain.ports`。"""
from __future__ import annotations

from ..domain.ports import (
    PINS,
    ROLE_VALUES,
    PinSpec,
    PortSpec,
    pin_table,
    pins_for_device,
    required_pin_names,
)

__all__ = [
    "PinSpec",
    "PortSpec",
    "PINS",
    "ROLE_VALUES",
    "pins_for_device",
    "required_pin_names",
    "pin_table",
]
