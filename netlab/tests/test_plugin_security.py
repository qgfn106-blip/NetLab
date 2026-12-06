"""A09 插件安全边界测试：信任策略、授权持久化、运行时审计守卫。"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from netlab.plugins.manager import PluginManager
from netlab.plugins.security import (
    PluginSecurityPolicy,
    PluginTrustStore,
    security_capabilities,
)


def _manifest(plugin_id: str = "com.example.guard", *, trust: str = "unverified", permissions=None):
    return SimpleNamespace(
        id=plugin_id,
        version="1.0.0",
        permissions=list(permissions or ["recorder", "analysis"]),
        capabilities=["compute"],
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
    denied = policy.evaluate(manifest, tmp_path / "com.example.guard")
    assert denied.allowed is False
    store.grant(manifest, granted_by="pytest")
    allowed = policy.evaluate(manifest, tmp_path / "com.example.guard")
    assert allowed.allowed is True
    assert allowed.trust == "trusted"
    reloaded = PluginTrustStore(tmp_path / "trust.json")
    assert reloaded.is_granted(manifest)


def test_unverified_plugin_rejected_by_production_policy(tmp_path: Path) -> None:
    policy = PluginSecurityPolicy(allow_unverified=False)
    decision = policy.evaluate(_manifest(), tmp_path / "com.example.guard")
    assert decision.allowed is False
    assert "未声明 trust" in "".join(decision.reasons)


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
    manager = PluginManager(root=root, data_root=data)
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
    manager = PluginManager(root=root, data_root=data)
    manager.scan(load=True)
    assert (data / "com.example.guard" / "guard.json").is_file()
    manager.unload_all()
