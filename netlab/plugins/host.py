"""插件宿主：扫描/加载/卸载/启停/重载的唯一应用入口。"""
from __future__ import annotations

from typing import Any


class PluginHost:
    def __init__(self, manager: Any = None) -> None:
        if manager is None:
            from .manager import get_plugin_manager

            manager = get_plugin_manager()
        self._manager = manager

    def scan(self, *, load: bool = True) -> list[dict[str, Any]]:
        return self._manager.scan(load=load)

    def unload(self, plugin_id: str) -> dict[str, Any]:
        return self._manager.unload(plugin_id)

    def reload(self, plugin_id: str) -> dict[str, Any]:
        return self._manager.reload(plugin_id)

    def enable(self, plugin_id: str) -> dict[str, Any]:
        return self._manager.set_enabled(plugin_id, True)

    def disable(self, plugin_id: str) -> dict[str, Any]:
        return self._manager.set_enabled(plugin_id, False)

    def shutdown(self) -> None:
        self._manager.unload_all()
