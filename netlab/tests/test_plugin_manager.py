"""R40 插件包加载器测试。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from netlab.core.compute.computes import COMPUTE_SPECS
from netlab.core.model.engine_registry import ENGINE_SPECS, EngineRegistry
from netlab.core.model.plugins import PluginManager, version_satisfies
from netlab.plugins.security import PluginSecurityPolicy
from netlab.plugin_api.v1 import PluginContext


def _write_plugin(
    root: Path, plugin_id: str = "com.example.demo", *, version: str = "1.0.0"
) -> None:
    directory = root / plugin_id
    directory.mkdir(parents=True)
    manifest = {
        "schema": "netlab-plugin/1",
        "id": plugin_id,
        "name": "Demo",
        "version": version,
        "plugin_api": "1.0",
        "netlab": ">=3.0 <4.0",
        "entry": "plugin:register",
        "capabilities": ["compute"],
    }
    (directory / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    (directory / "plugin.py").write_text(
        "from netlab.plugin_api.v1 import ComputeSpec\n\n"
        "def register(ctx):\n"
        "    ctx.register_compute(ComputeSpec(\n"
        "        kind='double', label='Double', group='测试', description='', params=(),\n"
        "        factory=lambda params: (lambda ctx: {}),\n"
        "    ))\n",
        encoding="utf-8",
    )


def test_plugin_context_data_path_stays_inside_data_dir(tmp_path: Path) -> None:
    context = PluginContext("com.example.demo", tmp_path, tmp_path / "data")
    assert context.data_path("cache/a.json") == (tmp_path / "data" / "cache" / "a.json").resolve()
    with pytest.raises(ValueError, match="相对路径"):
        context.data_path(str(tmp_path / "absolute.json"))
    with pytest.raises(ValueError, match="越界"):
        context.data_path("../escape.json")


def test_plugin_scan_loads_and_disable_unloads(tmp_path: Path) -> None:
    _write_plugin(tmp_path)
    manager = PluginManager(root=tmp_path, data_root=tmp_path / "data", security_policy=PluginSecurityPolicy(allow_unverified=True))
    records = manager.scan(load=True)
    assert len(records) == 1
    assert records[0]["status"] == "loaded", records[0]
    kind = "com.example.demo.double"
    assert kind in COMPUTE_SPECS
    assert manager.set_enabled("com.example.demo", False)["status"] == "disabled"
    assert kind not in COMPUTE_SPECS
    manager.set_enabled("com.example.demo", True)
    assert kind in COMPUTE_SPECS

    # 清理全局注册表，避免影响后续用例
    manager.set_enabled("com.example.demo", False)


def test_plugin_rejects_invalid_manifest(tmp_path: Path) -> None:
    directory = tmp_path / "bad"
    directory.mkdir()
    (directory / "plugin.json").write_text("{", encoding="utf-8")
    manager = PluginManager(root=tmp_path, data_root=tmp_path / "data", security_policy=PluginSecurityPolicy(allow_unverified=True))
    records = manager.scan(load=True)
    assert records and records[0]["status"] == "error"


def test_version_satisfies() -> None:
    assert version_satisfies("3.19.0", ">=3.0 <4.0")
    assert not version_satisfies("2.0.0", ">=3.0 <4.0")
    assert version_satisfies("1.2.3", "1.2.3")
    with pytest.raises(ValueError):
        version_satisfies("1.0.0", "nope")

def test_plugin_manifest_permission_gate_rejects_ungranted(tmp_path: Path) -> None:
    """权限边界：manifest 声明未授权权限时，插件代码不会被执行。"""
    _write_plugin(tmp_path)
    manifest_path = tmp_path / "com.example.demo" / "plugin.json"
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    payload["permissions"] = ["network:outbound"]
    manifest_path.write_text(json.dumps(payload), encoding="utf-8")
    manager = PluginManager(root=tmp_path, data_root=tmp_path / "data", security_policy=PluginSecurityPolicy(allow_unverified=True))
    records = manager.scan(load=True)
    assert records and records[0]["status"] == "error"
    assert "插件权限声明被拒绝" in records[0]["error"]


def _write_engine_plugin(root: Path, plugin_id: str = "com.example.engine") -> None:
    directory = root / plugin_id
    directory.mkdir(parents=True)
    manifest = {
        "schema": "netlab-plugin/1",
        "id": plugin_id,
        "name": "Engine Demo",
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
        "        mode='engine-demo', label='Engine Demo', description='',\n"
        "        factory=lambda scene: object(),\n"
        "    ))\n",
        encoding="utf-8",
    )


def test_plugin_manager_uses_injected_engine_registry(tmp_path: Path) -> None:
    """N-07: 每个 PluginManager 可绑定独立引擎注册表，互不污染全局。"""
    _write_engine_plugin(tmp_path)
    registry = EngineRegistry()
    manager = PluginManager(
        root=tmp_path,
        data_root=tmp_path / "data",
        engine_registry=registry,
        security_policy=PluginSecurityPolicy(allow_unverified=True),
    )
    records = manager.scan(load=True)
    assert records and records[0]["status"] == "loaded", records
    assert "engine-demo" in registry.specs
    assert "engine-demo" not in ENGINE_SPECS
    manager.set_enabled("com.example.engine", False)
    assert "engine-demo" not in registry.specs


def test_plugin_context_enforces_manifest_capabilities(tmp_path: Path) -> None:
    """N-08: PluginContext 经 PluginFacade 在注册时立即校验能力声明。"""
    _write_plugin(tmp_path)
    plugin_py = tmp_path / "com.example.demo" / "plugin.py"
    plugin_py.write_text(
        "def register(ctx):\n"
        "    ctx.register_visual(None)\n",
        encoding="utf-8",
    )
    manager = PluginManager(root=tmp_path, data_root=tmp_path / "data", security_policy=PluginSecurityPolicy(allow_unverified=True))
    records = manager.scan(load=True)
    assert len(records) == 1
    assert records[0]["status"] == "error"
    assert "未在 manifest 声明能力" in records[0]["error"]
