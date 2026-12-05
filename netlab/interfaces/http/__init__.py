"""HTTP 接口：FastAPI 应用由 server 层装配，接口层只暴露稳定入口。"""
from __future__ import annotations

from typing import Any


def create_app() -> Any:
    from ...server import get_app

    return get_app()
