"""插件子系统：统一生命周期、权限闸门、沙箱诊断与稳定 API 边界。"""
from __future__ import annotations

from .permissions import PERMISSION_CATALOG, PermissionPolicy, PluginPermissionError
from .registry import PluginRegistry


def __getattr__(name: str):
    if name in {"PluginManager", "PluginManifest", "PluginRecord", "get_plugin_manager", "PLUGIN_ROOT", "LOCKFILE_NAME", "MAX_MANIFEST_BYTES", "REQUIRED_PLUGIN_IDS"}:
        from . import manager

        return getattr(manager, name)
    raise AttributeError(name)


__all__ = ["PERMISSION_CATALOG", "PermissionPolicy", "PluginPermissionError", "PluginRegistry"]
