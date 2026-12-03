from __future__ import annotations

import pytest

from netlab.core.model.engine_registry import (
    ENGINE_SPECS,
    EngineRegistry,
    allowed_kinds,
    create_engine,
    engine_catalog,
    engine_registry_scope,
    register_engine,
)
from netlab.core.compute.simulation import Simulation
from netlab.core.model.networks import NetworkContainer
from netlab.core.model.project import build_project, compute_checksum, validate_project
from netlab.core.model.scene import Scene
from netlab.core.model.scene_engines import SignalEngine
from netlab.core.model.scene_types import is_known_mode
from netlab.plugin_api.v1 import EngineSpec


def _spec(mode: str) -> EngineSpec:
    return EngineSpec(mode=mode, label=mode, description=mode, factory=lambda scene: object())


def test_engine_scope_isolates_registrations() -> None:
    before = set(ENGINE_SPECS)
    with engine_registry_scope():
        register_engine(_spec("scope-demo"))
        assert "scope-demo" in ENGINE_SPECS
        assert any(item["mode"] == "scope-demo" for item in engine_catalog())
    assert "scope-demo" not in ENGINE_SPECS
    assert set(ENGINE_SPECS) == before


def test_engine_scope_inherit_and_nested() -> None:
    with engine_registry_scope():
        register_engine(_spec("scope-outer"))
        with engine_registry_scope(inherit=True):
            assert "scope-outer" in ENGINE_SPECS
            register_engine(_spec("scope-inner"))
            assert "scope-inner" in ENGINE_SPECS
        assert "scope-inner" not in ENGINE_SPECS
        assert "scope-outer" in ENGINE_SPECS
    assert "scope-outer" not in ENGINE_SPECS


def test_engine_scope_restores_after_exception() -> None:
    before = dict(ENGINE_SPECS)
    with pytest.raises(RuntimeError):
        with engine_registry_scope():
            register_engine(_spec("scope-boom"))
            raise RuntimeError("boom")
    assert ENGINE_SPECS == before


def test_engine_registry_container_is_isolated_from_process_registry() -> None:
    registry = EngineRegistry()
    registry.register(_spec("scope-container"))
    assert "scope-container" in registry.specs
    assert "scope-container" not in ENGINE_SPECS
    assert create_engine("scope-container", object(), registry=registry) is not None
    registry.unregister("scope-container")
    assert not registry.specs
    assert "scope-container" not in ENGINE_SPECS


def test_engine_scope_yields_injectable_registry() -> None:
    with engine_registry_scope() as registry:
        assert isinstance(registry, EngineRegistry)
        registry.register(_spec("scope-yield"))
        assert "scope-yield" in ENGINE_SPECS


def test_scene_accepts_injected_engine_registry() -> None:
    registry = EngineRegistry()
    registry.register(_spec("scope-scene"))
    scene = Scene("scope-scene", engine_registry=registry)
    assert scene.engine_registry is registry
    assert scene.mode == "scope-scene"


def test_network_container_propagates_injected_registry_to_new_networks() -> None:
    registry = EngineRegistry()
    initial = Simulation(Scene("signal", engine_registry=registry))
    container = NetworkContainer(initial, engine_registry=registry)
    created = container.add_network("第二网络", mode="signal")
    assert container.simulation(created["id"]).scene.engine_registry is registry


def test_kind_whitelist_and_catalog_use_injected_registry() -> None:
    registry = EngineRegistry()
    registry.register(
        EngineSpec(
            mode="scope-kind",
            label="scope-kind",
            description="scope-kind",
            factory=lambda scene: object(),
            node_kinds=("only",),
        ),
        plugin_id="com.example.scope",
    )
    assert allowed_kinds("scope-kind", registry=registry) == ("only",)
    catalog = [item for item in engine_catalog(registry) if item["mode"] == "scope-kind"]
    assert catalog and catalog[0]["plugin_id"] == "com.example.scope"


def test_is_known_mode_accepts_injected_registry() -> None:
    registry = EngineRegistry()
    registry.register(_spec("scope-mode"))
    assert is_known_mode("scope-mode", registry=registry)
    assert not is_known_mode("scope-mode")
    assert is_known_mode("signal", registry=registry)


def test_validate_project_accepts_scoped_plugin_mode() -> None:
    registry = EngineRegistry()
    registry.register(
        EngineSpec(
            mode="scope-project",
            label="scope-project",
            description="scope-project",
            factory=lambda scene: SignalEngine(scene),
        )
    )
    sim = Simulation(Scene("signal", engine_registry=registry))
    project = build_project(sim)
    project["networks"][0]["scene"]["mode"] = "scope-project"
    project["checksum"] = compute_checksum(project)

    validated = validate_project(project, engine_registry=registry)
    assert validated["networks"][0]["scene"]["mode"] == "scope-project"
