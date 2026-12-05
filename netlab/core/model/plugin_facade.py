"""兼容 shim：实现已迁移到 netlab.plugins.plugin_facade。"""
from ...plugins.plugin_facade import PluginFacade, PluginFacadeError

__all__ = ["PluginFacade", "PluginFacadeError"]
