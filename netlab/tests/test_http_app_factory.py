"""A04: HTTP 应用工厂必须每次创建独立 AppContainer，不再依赖 netlab.server 全局。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from netlab.interfaces.http.app import create_app


def test_create_app_builds_two_independent_containers(monkeypatch) -> None:
    app_a = create_app()
    app_b = create_app()

    container_a = app_a.state.container
    container_b = app_b.state.container
    assert app_a is not app_b
    assert container_a is not container_b
    assert container_a.services is not container_b.services
    assert container_a.network is not container_b.network
    assert container_a.engine_registry is not container_b.engine_registry

    # 旧兼容入口即使不可用，正式工厂也不能依赖它。
    import netlab.server as legacy_server

    def _explode():
        raise AssertionError("create_app 不得回退到 netlab.server.get_app")

    monkeypatch.setattr(legacy_server, "get_app", _explode)
    app_c = create_app()
    assert app_c.state.container is not container_a


def test_network_state_is_per_app_instance() -> None:
    app_a = create_app()
    app_b = create_app()
    client_a = TestClient(app_a)
    client_b = TestClient(app_b)

    response = client_a.get("/api/network/states")
    assert response.status_code == 200, response.text
    created = client_a.post("/api/network/state", json={"action": "create", "name": "A-only"})
    assert created.status_code == 200, created.text

    states_a = client_a.get("/api/network/states").json()
    states_b = client_b.get("/api/network/states").json()
    assert states_a != states_b
    assert any("A-only" in str(item) for item in (states_a.get("states") or []))
    assert not any("A-only" in str(item) for item in (states_b.get("states") or []))
