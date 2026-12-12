"""A06：插件作用域隔离测试（项目/应用级插件执行上下文互不影响）。"""

from __future__ import annotations

import json
from pathlib import Path

from netlab.core.model.engine_registry import EngineRegistry
from netlab.plugins.manager import PluginManager
from netlab.plugins.security import PluginSecurityPolicy


def _write_engine_plugin(root: Path, plugin_id: str = "com.example.engine") -> None:
    directory = root / plugin_id
    directory.mkdir(parents=True)
    manifest = {
        "schema": "netlab-plugin/1",
        "id": plugin_id,
        "name": "Scope Engine",
        "version": "1.0.0",
        "plugin_api": "1.0",
        "netlab": ">=3.0 <4.0",
        "entry": "plugin:register",
        "capabilities": ["engine"],
    }
    (directory / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    (directory / "plugin.py").write_text(
        "from netlab.plugin_api.v1 import EngineSpec\n\n"
        "def register(ctx):\n"
        "    ctx.register_engine(EngineSpec(\n"
        "        mode='scope-demo', label='Scope Demo', description='',\n"
        "        factory=lambda scene: object(),\n"
        "    ))\n",
        encoding="utf-8",
    )


def _write_broken_plugin(root: Path, plugin_id: str = "com.example.broken") -> None:
    directory = root / plugin_id
    directory.mkdir(parents=True)
    manifest = {
        "schema": "netlab-plugin/1",
        "id": plugin_id,
        "name": "Broken",
        "version": "1.0.0",
        "plugin_api": "1.0",
        "netlab": ">=3.0 <4.0",
        "entry": "plugin:register",
        "capabilities": ["engine"],
    }
    (directory / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    (directory / "plugin.py").write_text(
        "raise RuntimeError('boom during plugin import')\n",
        encoding="utf-8",
    )


def _manager(root: Path, registry: EngineRegistry | None = None) -> PluginManager:
    return PluginManager(
        root=root,
        data_root=root / "data",
        engine_registry=registry or EngineRegistry(),
        security_policy=PluginSecurityPolicy(allow_unverified=True),
    )


def test_two_managers_isolate_load_disable_unload(tmp_path: Path) -> None:
    root_a = tmp_path / "a" / "plugins"
    root_b = tmp_path / "b" / "plugins"
    _write_engine_plugin(root_a)
    _write_engine_plugin(root_b)
    registry_a = EngineRegistry()
    registry_b = EngineRegistry()
    manager_a = _manager(root_a, registry_a)
    manager_b = _manager(root_b, registry_b)

    manager_a.scan(load=True)
    assert manager_a.get_record("com.example.engine").status == "loaded"
    assert "scope-demo" in registry_a.modes()
    assert "scope-demo" not in registry_b.modes()

    manager_b.scan(load=True)
    assert manager_b.get_record("com.example.engine").status == "loaded"
    assert "scope-demo" in registry_b.modes()

    manager_a.set_enabled("com.example.engine", False)
    assert manager_a.get_record("com.example.engine").status == "disabled"
    assert manager_b.get_record("com.example.engine").status == "loaded"
    assert "scope-demo" in registry_b.modes()

    manager_a.unload("com.example.engine")
    assert manager_b.get_record("com.example.engine").status == "loaded"
    assert "scope-demo" in registry_b.modes()
    assert "scope-demo" not in registry_a.modes()


def test_broken_plugin_does_not_poison_other_plugins_or_managers(tmp_path: Path) -> None:
    root_a = tmp_path / "a" / "plugins"
    root_b = tmp_path / "b" / "plugins"
    _write_engine_plugin(root_a, "com.example.healthy")
    _write_broken_plugin(root_a)
    _write_engine_plugin(root_b, "com.example.healthy")
    registry_a = EngineRegistry()
    registry_b = EngineRegistry()
    manager_a = _manager(root_a, registry_a)
    manager_b = _manager(root_b, registry_b)

    manager_a.scan(load=True)
    assert manager_a.get_record("com.example.healthy").status == "loaded"
    assert manager_a.get_record("com.example.broken").status == "error"
    assert "scope-demo" in registry_a.modes()

    manager_b.scan(load=True)
    assert manager_b.get_record("com.example.healthy").status == "loaded"
    assert "scope-demo" in registry_b.modes()

    # 卸载 A 的坏插件不能影响 B 的健康插件或 A 的健康插件。
    manager_a.unload("com.example.broken")
    assert manager_a.get_record("com.example.healthy").status == "loaded"
    assert manager_b.get_record("com.example.healthy").status == "loaded"
    assert "scope-demo" in registry_b.modes()
