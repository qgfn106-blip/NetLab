"""插件用例：统一走 PluginManager，不直接操作插件模块。"""
from __future__ import annotations

from typing import Any


class PluginService:
    def __init__(self, manager: Any = None) -> None:
        if manager is None:
            from ...plugins.manager import get_plugin_manager

            manager = get_plugin_manager()
        self._manager = manager

    def list(self) -> list[dict[str, Any]]:
        return self._manager.summaries()

    def detail(self, plugin_id: str) -> dict[str, Any]:
        return self._manager.detail(plugin_id)

    def install(self, plugin_id: str) -> dict[str, Any]:
        self._manager.scan(load=True)
        return self._manager.detail(plugin_id)

    def enable(self, plugin_id: str) -> dict[str, Any]:
        return self._manager.set_enabled(plugin_id, True)

    def disable(self, plugin_id: str) -> dict[str, Any]:
        return self._manager.set_enabled(plugin_id, False)

    def unload(self, plugin_id: str) -> dict[str, Any]:
        return self._manager.unload(plugin_id)
