"""HTTP 依赖：提供应用服务单例。"""
from __future__ import annotations

from typing import Any

class _ServiceHolder:
    instance: Any = None


def get_services() -> Any:
    if _ServiceHolder.instance is None:
        from ....bootstrap import create_application_services

        _ServiceHolder.instance = create_application_services()
    return _ServiceHolder.instance
