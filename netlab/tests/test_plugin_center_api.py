"""插件中心 HTTP API 集成测试（真实 FastAPI 路由 + 临时插件目录）。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from netlab.core.model.plugins import PluginManager
from netlab.plugins.security import PluginSecurityPolicy
from netlab.plugin_center import PluginCenterService
from netlab.server import app
import netlab.server_plugin_center as server_plugin_center


def _manifest(plugin_id: str) -> dict:
    return {
        "schema": "netlab-plugin/1",
        "id": plugin_id,
        "name": "ApiDemo",
        "version": "1.0.0",
        "plugin_api": "1.0",
        "netlab": ">=3.0 <4.0",
        "entry": "plugin:register",
        "capabilities": ["compute"],
        "permissions": ["filesystem:plugin_data"],
        "configuration": {
            "type": "object",
            "properties": {"gain": {"type": "number", "default": 2.0}},
            "additionalProperties": False,
        },
    }


def _write_plugin(root: Path) -> None:
    target = root / "com.example.apidemo"
    target.mkdir(parents=True, exist_ok=True)
    (target / "plugin.json").write_text(json.dumps(_manifest("com.example.apidemo")), encoding="utf-8")
    (target / "plugin.py").write_text(
        "from netlab.plugin_api.v1 import ComputeSpec\n\n"
        "def register(ctx):\n"
        "    ctx.register_compute(ComputeSpec(\n"
        "        kind='double', label='Double', group='test', description='',\n"
        "        params=(), factory=lambda params: (lambda ctx: {}),\n"
        "    ))\n",
        encoding="utf-8",
    )


@pytest.fixture()
def client(tmp_path: Path):
    root = tmp_path / "plugins"
    root.mkdir(parents=True, exist_ok=True)
    _write_plugin(root)
    manager = PluginManager(root=root, data_root=tmp_path / "data", security_policy=PluginSecurityPolicy(allow_unverified=True))
    service = PluginCenterService(manager=manager)
    original = server_plugin_center.get_plugin_center
    server_plugin_center.get_plugin_center = lambda: service
    try:
        with TestClient(app) as test_client:
            yield test_client, service
    finally:
        server_plugin_center.get_plugin_center = original
        for plugin_id in list(manager._records):
            try:
                manager.unload(plugin_id)
            except Exception:
                pass


def test_plugin_center_http_flow(client) -> None:
    http, service = client
    overview = http.get("/api/plugins/center")
    assert overview.status_code == 200
    assert "summary" in overview.json()

    scan = http.post("/api/plugins/center/scan", json={"load": False})
    assert scan.status_code == 200
    item = next(item for item in scan.json()["plugins"] if item["plugin_id"] == "com.example.apidemo")
    assert item["status"] in {"ready", "discovered"}

    loaded = http.post("/api/plugins/center/com.example.apidemo/load")
    assert loaded.status_code == 200
    assert loaded.json()["status"] == "loaded"

    detail = http.get("/api/plugins/center/com.example.apidemo")
    assert detail.status_code == 200
    body = detail.json()
    for key in (
        "plugin",
        "manifest",
        "dependencies",
        "permissions",
        "configuration",
        "runtime",
        "logs",
        "diagnostics",
        "files",
    ):
        assert key in body

    config = http.get("/api/plugins/center/com.example.apidemo/config")
    assert config.status_code == 200
    assert config.json()["values"]["gain"] == 2.0
    saved = http.put("/api/plugins/center/com.example.apidemo/config", json={"values": {"gain": 3.5}})
    assert saved.status_code == 200
    assert saved.json()["values"]["gain"] == 3.5

    disabled = http.post("/api/plugins/center/com.example.apidemo/enable", json={"enabled": False})
    assert disabled.status_code == 200
    assert disabled.json()["status"] == "disabled"

    enabled = http.post("/api/plugins/center/com.example.apidemo/enable", json={"enabled": True})
    assert enabled.status_code == 200
    assert enabled.json()["status"] == "loaded"

    diagnostics = http.get("/api/plugins/center/diagnostics")
    assert diagnostics.status_code == 200
    assert "checks" in diagnostics.json()

    deleted = http.delete("/api/plugins/center/com.example.apidemo", params={"cascade": True})
    assert deleted.status_code == 200
    assert deleted.json()["removed"] == ["com.example.apidemo"]
    assert not (service.manager.root / "com.example.apidemo").exists()
    assert (service.manager.root / ".trash").is_dir()


def test_plugin_center_http_not_found(client) -> None:
    http, _ = client
    assert http.get("/api/plugins/center/com.example.missing").status_code == 404
