"""A09 插件安全边界测试：信任策略、授权持久化、运行时审计守卫。"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from netlab.plugins.manager import PluginManager
from netlab.plugins.security import (
    PluginSecurityPolicy,
    PluginTrustRecord,
    PluginTrustStore,
    _manifest_digest,
    plugin_content_digest,
    security_capabilities,
)


def _manifest(plugin_id: str = "com.example.guard", *, trust: str = "unverified", permissions=None):
    return SimpleNamespace(
        id=plugin_id,
        version="1.0.0",
        permissions=list(permissions or ["recorder", "analysis"]),
        capabilities=["compute"],
        dependencies={},
        trust=trust,
    )


def _write_plugin(root: Path, plugin_id: str, *, trust: str = "unverified", permissions=None) -> None:
    directory = root / plugin_id
    directory.mkdir(parents=True)
    manifest = {
        "schema": "netlab-plugin/1",
        "id": plugin_id,
        "name": "Guard",
        "version": "1.0.0",
        "plugin_api": "1.0",
        "netlab": ">=3.0 <4.0",
        "entry": "plugin:register",
        "capabilities": ["compute"],
        "permissions": list(permissions or ["recorder", "analysis"]),
        "trust": trust,
    }
    (directory / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    code = '''from netlab.plugin_api.v1 import ComputeSpec
import json, os, socket, subprocess
from pathlib import Path


def register(ctx):
    results = {}
    outside = Path(ctx.plugin_dir).parent / "outside.txt"
    checks = {
        "read_outside": lambda: open(outside, "r", encoding="utf-8").read(),
        "write_outside": lambda: open(Path(ctx.plugin_dir).parent / "written.txt", "w").write("x"),
        "network": lambda: socket.socket().close(),
        "subprocess": lambda: subprocess.run(["cmd", "/c", "echo", "hi"], capture_output=True),
        "ctypes": lambda: __import__("ctypes").CDLL("kernel32.dll"),
    }
    for name, fn in checks.items():
        try:
            fn()
        except Exception as exc:
            results[name] = type(exc).__name__
        else:
            results[name] = "ALLOWED"
    target = Path(ctx.data_dir) / "guard.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(results), encoding="utf-8")
    ctx.register_compute(ComputeSpec(
        kind="guard_demo", label="Guard", group="test", description="", params=(),
        factory=lambda params: (lambda ctx: {}),
    ))
'''
    (directory / "plugin.py").write_text(code, encoding="utf-8")


def test_capability_matrix_is_honest() -> None:
    caps = security_capabilities()
    assert caps["capabilities"]["filesystem_isolation"] is False
    assert caps["capabilities"]["network_isolation"] is False
    assert "audit" in caps["in_process_guard"]
    assert caps["os_isolation_available"] is False


def test_isolated_plugin_rejected_without_os_isolation(tmp_path: Path) -> None:
    policy = PluginSecurityPolicy(allow_unverified=True)
    decision = policy.evaluate(_manifest(trust="isolated"), tmp_path / "com.example.guard")
    assert decision.allowed is False
    assert "没有可靠" in "".join(decision.reasons)


def test_trusted_plugin_requires_persistent_grant(tmp_path: Path) -> None:
    store = PluginTrustStore(tmp_path / "trust.json")
    policy = PluginSecurityPolicy(allow_unverified=False, trust_store=store)
    manifest = _manifest(trust="trusted")
    plugin_dir = tmp_path / "com.example.guard"
    plugin_dir.mkdir()
    (plugin_dir / "plugin.py").write_text("VALUE = 1\n", encoding="utf-8")
    denied = policy.evaluate(manifest, plugin_dir)
    assert denied.allowed is False
    store.grant(manifest, plugin_root=plugin_dir, granted_by="pytest")
    allowed = policy.evaluate(manifest, plugin_dir)
    assert allowed.allowed is True
    assert allowed.trust == "trusted"
    reloaded = PluginTrustStore(tmp_path / "trust.json")
    assert reloaded.is_granted(manifest, plugin_dir)


def test_tampered_plugin_code_invalidates_grant(tmp_path: Path) -> None:
    store = PluginTrustStore(tmp_path / "trust.json")
    policy = PluginSecurityPolicy(allow_unverified=False, trust_store=store)
    manifest = _manifest(trust="trusted")
    plugin_dir = tmp_path / "com.example.guard"
    plugin_dir.mkdir()
    code = plugin_dir / "plugin.py"
    code.write_text("VALUE = 1\n", encoding="utf-8")
    store.grant(manifest, plugin_root=plugin_dir, granted_by="pytest")
    assert policy.evaluate(manifest, plugin_dir).allowed is True
    code.write_text("VALUE = 2\n", encoding="utf-8")
    assert store.is_granted(manifest, plugin_dir) is False
    denied = policy.evaluate(manifest, plugin_dir)
    assert denied.allowed is False
    assert "授权" in "".join(denied.reasons)


def test_dependency_change_invalidates_grant(tmp_path: Path) -> None:
    store = PluginTrustStore(tmp_path / "trust.json")
    manifest = _manifest(trust="trusted")
    plugin_dir = tmp_path / "com.example.guard"
    plugin_dir.mkdir()
    (plugin_dir / "plugin.py").write_text("VALUE = 1\n", encoding="utf-8")
    store.grant(manifest, plugin_root=plugin_dir, granted_by="pytest")
    changed = _manifest(trust="trusted")
    changed.dependencies = {"netlab.extra": ">=1.0"}
    assert store.is_granted(changed, plugin_dir) is False


def test_legacy_manifest_only_grant_is_migrated(tmp_path: Path) -> None:
    manifest = _manifest(trust="trusted")
    plugin_dir = tmp_path / "com.example.guard"
    plugin_dir.mkdir()
    (plugin_dir / "plugin.py").write_text("VALUE = 1\n", encoding="utf-8")
    legacy = PluginTrustStore(tmp_path / "legacy.json")
    legacy._records[manifest.id] = PluginTrustRecord(
        plugin_id=manifest.id,
        version=manifest.version,
        digest=_manifest_digest(manifest),
        granted_by="pytest",
        granted_at="2020-01-01T00:00:00+00:00",
        permissions=tuple(manifest.permissions),
        digest_version="manifest-1",
    )
    assert legacy.is_granted(manifest, plugin_dir) is True
    record = legacy.get(manifest.id)
    assert record is not None
    assert record.digest_version == "plugin-content-1"
    assert record.digest != _manifest_digest(manifest)


def test_unverified_plugin_rejected_by_production_policy(tmp_path: Path) -> None:
    policy = PluginSecurityPolicy(allow_unverified=False)
    decision = policy.evaluate(_manifest(), tmp_path / "com.example.guard")
    assert decision.allowed is False
    assert "未声明 trust" in "".join(decision.reasons)


def test_policy_defaults_to_denying_unverified(tmp_path: Path) -> None:
    decision = PluginSecurityPolicy().evaluate(_manifest(), tmp_path / "com.example.guard")
    assert decision.allowed is False


def test_manager_blocks_isolated_plugin_scan(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    _write_plugin(root, "com.example.guard", trust="isolated")
    manager = PluginManager(root=root, data_root=tmp_path / "data")
    manager.scan(load=False)
    record = manager._records["com.example.guard"]
    assert record.status == "blocked"
    assert record.security["allowed"] is False


def test_runtime_guard_blocks_unauthorized_operations(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    data = tmp_path / "data"
    data.mkdir(parents=True)
    _write_plugin(root, "com.example.guard")
    (root / "outside.txt").write_text("secret", encoding="utf-8")
    manager = PluginManager(
        root=root, data_root=data, security_policy=PluginSecurityPolicy(allow_unverified=True)
    )
    manager.scan(load=True)
    record = manager._records["com.example.guard"]
    assert record.status == "loaded", record.error
    results = json.loads((data / "com.example.guard" / "guard.json").read_text(encoding="utf-8"))
    assert results == {
        "read_outside": "PermissionError",
        "write_outside": "PermissionError",
        "network": "PermissionError",
        "subprocess": "PermissionError",
        "ctypes": "PermissionError",
    }
    manager.unload_all()


def test_data_dir_write_is_allowed(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    data = tmp_path / "data"
    _write_plugin(root, "com.example.guard")
    manager = PluginManager(
        root=root, data_root=data, security_policy=PluginSecurityPolicy(allow_unverified=True)
    )
    manager.scan(load=True)
    assert (data / "com.example.guard" / "guard.json").is_file()
    manager.unload_all()


def test_plugin_data_root_is_excluded_from_content_digest(tmp_path: Path) -> None:
    manifest = _manifest(trust="trusted")
    plugin_dir = tmp_path / "com.example.guard"
    data_dir = plugin_dir / "var"
    data_dir.mkdir(parents=True)
    (plugin_dir / "plugin.py").write_text("VALUE = 1\n", encoding="utf-8")
    before = plugin_content_digest(manifest, plugin_dir, data_root=data_dir)
    (data_dir / "runtime.log").write_text("write me\n", encoding="utf-8")
    (data_dir / "state.db").write_bytes(b"\x00\x01")
    assert plugin_content_digest(manifest, plugin_dir, data_root=data_dir) == before
    assert plugin_content_digest(manifest, plugin_dir) != before


def test_runtime_data_write_keeps_trust_grant_valid(tmp_path: Path) -> None:
    manifest = _manifest(trust="trusted")
    plugin_dir = tmp_path / "com.example.guard"
    data_dir = plugin_dir / "var"
    data_dir.mkdir(parents=True)
    (plugin_dir / "plugin.py").write_text("VALUE = 1\n", encoding="utf-8")
    store = PluginTrustStore(tmp_path / "trust.json")
    store.grant(manifest, plugin_root=plugin_dir, granted_by="pytest", data_root=data_dir)
    assert store.is_granted(manifest, plugin_dir, data_root=data_dir) is True
    (data_dir / "journal.db").write_text("runtime state\n", encoding="utf-8")
    # 数据目录内的运行期写入不改变摘要，授权仍有效；不传 data_root 时本来会被当成代码。
    assert store.is_granted(manifest, plugin_dir, data_root=data_dir) is True
    assert store.is_granted(manifest, plugin_dir) is False
    assert PluginSecurityPolicy(trust_store=store).evaluate(
        manifest, plugin_dir, data_root=data_dir
    ).allowed is True
