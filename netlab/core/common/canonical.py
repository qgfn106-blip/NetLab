"""规范 JSON（跨语言稳定）：整数值浮点归一为整数，键排序、无空格。"""

from __future__ import annotations

import json
from typing import Any


def canonical_numbers(value: Any) -> Any:
    """把整数值的浮点数归一成整数，供校验和比较使用。"""
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        if value.is_integer() and abs(value) < 2**53:
            return int(value)
        return value
    if isinstance(value, dict):
        return {key: canonical_numbers(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [canonical_numbers(item) for item in value]
    return value


def canonical_json(payload: Any) -> str:
    return json.dumps(
        canonical_numbers(payload),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
