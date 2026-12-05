"""插件依赖解析统一入口。"""
from __future__ import annotations

from ..plugin_center.dependencies import DependencyError, DependencyResolution, DependencyResolver

__all__ = ["DependencyError", "DependencyResolution", "DependencyResolver"]
