"""插件注册表：统一视图，不复制 PluginManager 的安装逻辑。"""
from __future__ import annotations

from typing import Any


class PluginRegistry:
    def __init__(self, manager: Any = None) -> None:
        if manager is None:
            from .manager import get_plugin_manager

            manager = get_plugin_manager()
        self._manager = manager

    def summaries(self) -> list[dict[str, Any]]:
        return self._manager.summaries()

    def capability_catalog(self) -> dict[str, Any]:
        return self._manager.capability_catalog()

    def detail(self, plugin_id: str) -> dict[str, Any]:
        return self._manager.detail(plugin_id)

    def required_issues(self) -> list[dict[str, Any]]:
        return self._manager.required_issues()

    def __iter__(self):
        return iter(self._manager.summaries())
