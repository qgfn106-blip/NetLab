"""兼容 shim：实现已迁移到 netlab.plugins.plugin_permissions。"""
from ...plugins.plugin_permissions import PERMISSION_CATALOG, PermissionPolicy, PermissionReport, PluginPermissionError

__all__ = ["PERMISSION_CATALOG", "PermissionPolicy", "PermissionReport", "PluginPermissionError"]
