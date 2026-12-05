"""HTTP 应用创建入口，避免在模块导入时构建全局应用。"""
from __future__ import annotations

from typing import Any


def create_app() -> Any:
    from ...server import get_app

    return get_app()
