"""插件中心验收测试：扫描、校验、依赖、生命周期、配置与卸载。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from netlab.core.common.limits import ValidationError
from netlab.core.compute.computes import COMPUTE_SPECS
from netlab.core.model.plugins import PluginManager
from netlab.plugins.security import PluginSecurityPolicy
from netlab.plugin_center import PluginCenterService


def _manifest(plugin_id: str, **overrides) -> dict:
    payload = {
        "schema": "netlab-plugin/1",
        "id": plugin_id,
        "name": plugin_id.rsplit(".", 1)[-1].title(),
        "version": "1.0.0",
        "plugin_api": "1.0",
        "netlab": ">=3.0 <4.0",
        "entry": "plugin:register",
        "capabilities": ["compute"],
    }
    payload.update(overrides)
    return payload


def _write_plugin(
    root: Path,
    plugin_id: str,
    *,
    directory: str | None = None,
    version: str = "1.0.0",
    dependencies: dict[str, str] | None = None,
    permissions: list[str] | None = None,
    configuration: dict | None = None,
    code: str | None = None,
    manifest_extra: dict | None = None,
) -> Path:
    target = root / (directory or plugin_id)
    target.mkdir(parents=True, exist_ok=True)
    payload = _manifest(plugin_id, version=version)
    if dependencies is not None:
        payload["dependencies"] = dependencies
    if permissions is not None:
        payload["permissions"] = permissions
    if configuration is not None:
        payload["configuration"] = configuration
    if manifest_extra:
        payload.update(manifest_extra)
    (target / "plugin.json").write_text(json.dumps(payload), encoding="utf-8")
    if code is None:
        kind = plugin_id.rsplit(".", 1)[-1] + "_kind"
        code = (
            "from netlab.plugin_api.v1 import ComputeSpec\n\n"
            "def register(ctx):\n"
            f"    ctx.register_compute(ComputeSpec(\n"
            f"        kind={kind!r}, label='{kind}', group='test', description='',\n"
            "        params=(), factory=lambda params: (lambda ctx: {}),\n"
            "    ))\n"
        )
    (target / "plugin.py").write_text(code, encoding="utf-8")
    return target


def _make_center(tmp_path: Path) -> PluginCenterService:
    (tmp_path / "plugins").mkdir(parents=True, exist_ok=True)
    manager = PluginManager(root=tmp_path / "plugins", data_root=tmp_path / "data", security_policy=PluginSecurityPolicy(allow_unverified=True))
    return PluginCenterService(manager=manager)


def _cleanup(center: PluginCenterService) -> None:
    for plugin_id in list(center.manager._records):
        try:
            center.manager.unload(plugin_id)
        except Exception:
            pass


def test_empty_directory_scan_is_safe(tmp_path: Path) -> None:
    center = _make_center(tmp_path)
    result = center.scan()
    assert result["plugins"] == []
    assert result["summary"]["total"] == 0
    assert result["issues"] == []
    _cleanup(center)


def test_multiple_plugins_listed(tmp_path: Path) -> None:
    _write_plugin(tmp_path / "plugins", "com.example.one")
    _write_plugin(tmp_path / "plugins", "com.example.two")
    center = _make_center(tmp_path)
    result = center.scan()
    assert {item["plugin_id"] for item in result["plugins"]} == {"com.example.one", "com.example.two"}
    assert result["summary"]["total"] == 2
    _cleanup(center)


def test_missing_manifest_reported(tmp_path: Path) -> None:
    (tmp_path / "plugins" / "broken").mkdir(parents=True)
    center = _make_center(tmp_path)
    result = center.scan()
    item = next(item for item in result["plugins"] if item["directory"] == "broken")
    assert item["status"] == "missing_manifest"
    _cleanup(center)


def test_invalid_manifest_reported_without_crash(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    (root / "bad.json").mkdir(parents=True)
    (root / "bad.json" / "plugin.json").write_text("{not json", encoding="utf-8")
    center = _make_center(tmp_path)
    result = center.scan()
    item = next(item for item in result["plugins"] if item["directory"] == "bad.json")
    assert item["status"] == "invalid"
    _cleanup(center)


def test_duplicate_ids_reported(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    _write_plugin(root, "com.example.same", directory="com.example.first")
    _write_plugin(root, "com.example.same", directory="com.example.second")
    center = _make_center(tmp_path)
    result = center.scan()
    duplicates = [item for item in result["plugins"] if item["status"] == "duplicate"]
    assert len(duplicates) == 2
    assert result["summary"]["duplicate"] == 2
    _cleanup(center)


def test_incompatible_plugin_api_reported(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    _write_plugin(root, "com.example.api", manifest_extra={"plugin_api": "3.0"})
    center = _make_center(tmp_path)
    result = center.scan()
    item = result["plugins"][0]
    assert item["status"] == "invalid"
    assert any(issue["code"] == "manifest_invalid" for issue in item["issues"])
    _cleanup(center)


def test_incompatible_netlab_version_reported(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    _write_plugin(root, "com.example.future", manifest_extra={"netlab": ">=9.0"})
    center = _make_center(tmp_path)
    result = center.scan()
    item = result["plugins"][0]
    assert item["status"] == "incompatible"
    _cleanup(center)


def test_missing_dependency_reported_and_load_rejected(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    _write_plugin(root, "com.example.child", dependencies={"com.example.absent": ">=1.0"})
    center = _make_center(tmp_path)
    result = center.scan()
    item = result["plugins"][0]
    assert item["status"] == "discovered"
    assert any(issue["code"] == "missing_dependency" for issue in item["dependency_issues"])
    with pytest.raises(ValidationError):
        center.load("com.example.child")
    _cleanup(center)


def test_dependency_version_conflict_reported(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    _write_plugin(root, "com.example.base", version="1.0.0")
    _write_plugin(root, "com.example.child", dependencies={"com.example.base": ">=2.0"})
    center = _make_center(tmp_path)
    result = center.scan()
    child = next(item for item in result["plugins"] if item["plugin_id"] == "com.example.child")
    assert any(issue["code"] == "version_conflict" for issue in child["dependency_issues"])
    _cleanup(center)


def test_dependency_cycle_reported(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    _write_plugin(root, "com.example.a", dependencies={"com.example.b": ">=1.0"})
    _write_plugin(root, "com.example.b", dependencies={"com.example.a": ">=1.0"})
    center = _make_center(tmp_path)
    result = center.scan()
    assert result["cycles"], result
    assert any(issue["code"] == "cycle" for issue in result["dependency_issues"])
    with pytest.raises(ValidationError):
        center.load("com.example.a")
    _cleanup(center)


def test_single_plugin_load_registers_and_marks_loaded(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    _write_plugin(root, "com.example.single")
    center = _make_center(tmp_path)
    before = center.scan()
    assert before["plugins"][0]["status"] == "discovered"
    summary = center.load("com.example.single")
    assert summary["status"] == "loaded"
    assert "com.example.single.single_kind" in COMPUTE_SPECS
    _cleanup(center)


def test_load_dependencies_in_order(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    _write_plugin(root, "com.example.base")
    _write_plugin(root, "com.example.child", dependencies={"com.example.base": ">=1.0"})
    center = _make_center(tmp_path)
    center.scan()
    center.load("com.example.child")
    assert center.manager._records["com.example.base"].status == "loaded"
    assert center.manager._records["com.example.child"].status == "loaded"
    _cleanup(center)


def test_initialization_failure_rolls_back_registration(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    _write_plugin(
        root,
        "com.example.fail",
        code=(
            "from netlab.plugin_api.v1 import ComputeSpec\n\n"
            "def register(ctx):\n"
            "    ctx.register_compute(ComputeSpec(kind='fail_kind', label='Fail', group='test', description='', params=(), factory=lambda params: (lambda ctx: {})))\n"
            "    raise RuntimeError('boom')\n"
        ),
    )
    center = _make_center(tmp_path)
    center.scan()
    with pytest.raises(Exception):
        center.load("com.example.fail")
    assert "com.example.fail.fail_kind" not in COMPUTE_SPECS
    assert center.manager._records["com.example.fail"].status == "error"
    _cleanup(center)


def test_disable_unloads_and_leaves_no_registration(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    _write_plugin(root, "com.example.toggle")
    center = _make_center(tmp_path)
    center.scan()
    center.load("com.example.toggle")
    kind = "com.example.toggle.toggle_kind"
    assert kind in COMPUTE_SPECS
    summary = center.enable("com.example.toggle", False)
    assert summary["status"] == "disabled"
    assert kind not in COMPUTE_SPECS
    center.enable("com.example.toggle", True)
    assert kind in COMPUTE_SPECS
    _cleanup(center)


def test_unload_removes_registration(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    _write_plugin(root, "com.example.unload")
    center = _make_center(tmp_path)
    center.scan()
    center.load("com.example.unload")
    kind = "com.example.unload.unload_kind"
    assert kind in COMPUTE_SPECS
    summary = center.unload("com.example.unload")
    assert summary["status"] == "discovered"
    assert kind not in COMPUTE_SPECS
    _cleanup(center)


def test_destructive_uninstall_blocked_without_cascade(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    _write_plugin(root, "com.example.base")
    _write_plugin(root, "com.example.child", dependencies={"com.example.base": ">=1.0"})
    center = _make_center(tmp_path)
    center.scan()
    center.load("com.example.child")
    with pytest.raises(ValidationError):
        center.uninstall("com.example.base", cascade=False)
    assert (root / "com.example.base").is_dir()
    _cleanup(center)


def test_cascade_uninstall_moves_directories_to_trash(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    _write_plugin(root, "com.example.base")
    _write_plugin(root, "com.example.child", dependencies={"com.example.base": ">=1.0"})
    center = _make_center(tmp_path)
    center.scan()
    center.load("com.example.child")
    result = center.uninstall("com.example.base", cascade=True)
    assert set(result["removed"]) == {"com.example.base", "com.example.child"}
    assert not (root / "com.example.base").exists()
    assert not (root / "com.example.child").exists()
    trash = list((root / ".trash").iterdir())
    assert len(trash) == 2
    assert "com.example.base" not in COMPUTE_SPECS
    _cleanup(center)


def test_permissions_are_declared_and_manifest_gate_enforced(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    _write_plugin(
        root,
        "com.example.perms",
        permissions=["filesystem:plugin_data", "network:outbound", "unknown:scope"],
    )
    center = _make_center(tmp_path)
    detail = center.detail("com.example.perms")
    permissions = detail["permissions"]
    assert permissions["enforced"] is True
    assert permissions["mode"] == "manifest+runtime-audit"
    assert "加载前拒绝" in permissions["note"]
    assert "运行时审计守卫" in permissions["note"]
    names = {item["name"]: item for item in permissions["items"]}
    assert names["filesystem:plugin_data"]["granted"] is True
    assert names["network:outbound"]["granted"] is False
    assert any("unknown" in warning for warning in permissions["warnings"])
    _cleanup(center)


def test_center_reports_security_mode_and_api_compatibility(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    _write_plugin(root, "com.example.sec")
    center = _make_center(tmp_path)
    center.load("com.example.sec")
    detail = center.detail("com.example.sec")
    assert detail["plugin"]["api_compatibility"]["status"] == "deprecated"
    assert detail["plugin"]["api_compatibility"]["removal_version"] == "4.0.0"
    assert detail["security"]["trust"] == "unverified"
    assert detail["security"]["mode"] == "in-process-guarded"
    assert detail["platform_security"]["platform"]
    assert "filesystem_isolation" in detail["platform_security"]["capabilities"]
    overview = center.overview()
    assert overview["security"]["platform"] == detail["platform_security"]["platform"]
    _cleanup(center)


def test_configuration_defaults_validation_and_persistence(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    schema = {
        "type": "object",
        "properties": {
            "rate": {"type": "number", "default": 1.5, "minimum": 0},
            "mode": {"type": "string", "enum": ["fast", "safe"], "default": "safe"},
        },
        "required": ["rate", "mode"],
        "additionalProperties": False,
    }
    _write_plugin(root, "com.example.config", configuration=schema)
    center = _make_center(tmp_path)
    initial = center.detail("com.example.config")
    assert initial["configuration"]["values"] == {"rate": 1.5, "mode": "safe"}
    with pytest.raises(ValidationError):
        center.update_config("com.example.config", {"rate": -1})
    updated = center.update_config("com.example.config", {"rate": 2.0, "mode": "fast"})
    assert updated["values"] == {"rate": 2.0, "mode": "fast"}
    again = center.detail("com.example.config")["configuration"]["values"]
    assert again == {"rate": 2.0, "mode": "fast"}
    _cleanup(center)


def test_reload_is_consistent(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    _write_plugin(root, "com.example.reload")
    center = _make_center(tmp_path)
    center.scan()
    center.load("com.example.reload")
    kind = "com.example.reload.reload_kind"
    assert kind in COMPUTE_SPECS
    summary = center.reload("com.example.reload")
    assert summary["status"] == "loaded"
    assert kind in COMPUTE_SPECS
    assert len([key for key in COMPUTE_SPECS if key == kind]) == 1
    _cleanup(center)


def test_scan_does_not_execute_plugin_code(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    marker = root / "com.example.inert" / "executed.txt"
    _write_plugin(
        root,
        "com.example.inert",
        code=f"from pathlib import Path\nPath({str(marker)!r}).write_text('ran')\n",
    )
    center = _make_center(tmp_path)
    center.scan()
    assert not marker.exists()
    center.scan(load=True)
    assert marker.exists()
    _cleanup(center)


def test_plugin_data_directories_are_isolated(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    _write_plugin(root, "com.example.a")
    _write_plugin(root, "com.example.b")
    center = _make_center(tmp_path)
    first = center.configuration.path_for("com.example.a")
    second = center.configuration.path_for("com.example.b")
    assert first != second
    assert first.parent.name == "com.example.a"
    assert second.parent.name == "com.example.b"
    _cleanup(center)
