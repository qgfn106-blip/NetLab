"""插件权限目录稳定入口。"""
from .plugin_permissions import PERMISSION_CATALOG, PermissionPolicy, PermissionReport, PluginPermissionError

__all__ = ["PERMISSION_CATALOG", "PermissionPolicy", "PermissionReport", "PluginPermissionError"]
