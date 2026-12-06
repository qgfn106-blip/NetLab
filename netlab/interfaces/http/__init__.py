"""HTTP 接口层：应用工厂统一从这里导出。"""
from __future__ import annotations

from .app import FRONTEND_DIR, STATIC_DIR, create_app, fast_json

__all__ = ["create_app", "get_app", "FRONTEND_DIR", "STATIC_DIR", "fast_json"]


def get_app():
    """兼容旧导入：返回进程默认应用（新代码请直接调用 create_app）。"""
    from ...server import get_app as _get_default_app

    return _get_default_app()
