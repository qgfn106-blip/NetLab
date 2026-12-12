"""plugin_api 2.0 声明式注册协议测试（P4）。"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from netlab.core.model.engine_registry import EngineRegistry
from netlab.core.model.plugin_facade import PluginFacade
from netlab.core.model.plugins import PluginManager
from netlab.plugins.security import PluginSecurityPolicy
from netlab.core.model.scene import Scene
from netlab.plugin_api.v2 import (
    ComponentSpec,
    DomainSpec,
    EquationProviderSpec,
    PluginContextV2,
    PortTypeSpec,
    SolverSpec,
)

DEMO_PLUGIN = Path(__file__).resolve().parents[2] / "extensions" / "examples" / "netlab.mechanical_demo"


def test_v2_specs_are_frozen_and_carry_declarations() -> None:
    domain = DomainSpec(id="mechanical", label="机械域", quantities=("force", "velocity"))
    port = PortTypeSpec(name="force", label="力", domain="mechanical", unit="N")
    component = ComponentSpec(kind="mass", label="质量", domain="mechanical", params=("m",))
    provider = EquationProviderSpec(name="mechanical.newton_euler", label="Newton-Euler")
    solver = SolverSpec(kind="mechanical.explicit_euler", label="Euler", linear=False)

    assert domain.quantities == ("force", "velocity")
    assert port.unit == "N"
    assert component.params == ("m",)
    assert provider.name == "mechanical.newton_euler"
    assert solver.linear is False
    with pytest.raises(Exception):
        domain.id = "other"  # type: ignore[misc]


def test_plugin_context_v2_registers_five_capabilities(tmp_path: Path) -> None:
    context = PluginContextV2("com.example.demo", tmp_path, tmp_path / "data")
    context.register_domain(DomainSpec(id="mechanical", label="机械域"))
    context.register_port_type(PortTypeSpec(name="force", label="力"))
    context.register_component(ComponentSpec(kind="mass", label="质量", domain="mechanical"))
    context.register_equation_provider(EquationProviderSpec(name="mechanical.eq", label="方程"))
    context.register_solver(SolverSpec(kind="mechanical.solver", label="求解器"))

    assert [capability for capability, _ in context.registrations] == [
        "domain",
        "port_type",
        "component",
        "equation_provider",
        "solver",
    ]


def test_facade_stages_port_type_for_host(tmp_path: Path) -> None:
    facade = PluginFacade("com.example.demo", ["port_type"])
    spec = PortTypeSpec(name="force", label="力", domain="mechanical")

    facade.register_port_type(spec)

    assert facade.registrations == [("port_type", spec)]
    assert facade.port_types["force"] is spec


def test_manager_loads_mechanical_demo_and_unloads(tmp_path: Path) -> None:
    shutil.copytree(DEMO_PLUGIN, tmp_path / "netlab.mechanical_demo")
    manager = PluginManager(root=tmp_path, data_root=tmp_path / "data", security_policy=PluginSecurityPolicy(allow_unverified=True))

    records = manager.scan(load=True)

    assert len(records) == 1
    assert records[0]["status"] == "loaded"
    assert "netlab.mechanical_demo.mechanical" in manager.domains
    assert "netlab.mechanical_demo.force" in manager.port_types
    assert "netlab.mechanical_demo.velocity" in manager.port_types
    assert "netlab.mechanical_demo.mass" in manager.components
    assert "netlab.mechanical_demo.spring" in manager.components
    assert "netlab.mechanical_demo.damper" in manager.components
    assert "mechanical.newton_euler" in manager.equation_providers
    assert "mechanical.explicit_euler" in manager.solvers

    catalog = manager.capability_catalog()
    assert {item["id"] for item in catalog["domains"]} == {
        "netlab.mechanical_demo.mechanical"
    }
    assert {item["kind"] for item in catalog["components"]} == {
        "netlab.mechanical_demo.mass",
        "netlab.mechanical_demo.spring",
        "netlab.mechanical_demo.damper",
    }
    assert {item["name"] for item in catalog["port_types"]} == {
        "netlab.mechanical_demo.force",
        "netlab.mechanical_demo.velocity",
    }
    assert {item["name"] for item in catalog["equation_providers"]} == {
        "mechanical.newton_euler"
    }
    assert {item["kind"] for item in catalog["solvers"]} == {
        "mechanical.explicit_euler"
    }

    manager.unload("netlab.mechanical_demo")

    assert manager.domains == {}
    assert manager.components == {}
    assert manager.port_types == {}
    assert manager.equation_providers == {}
    assert manager.solvers == {}


def test_mechanical_demo_engine_compiles_and_runs(tmp_path: Path) -> None:
    shutil.copytree(DEMO_PLUGIN, tmp_path / "netlab.mechanical_demo")
    registry = EngineRegistry()
    manager = PluginManager(
        root=tmp_path,
        data_root=tmp_path / "data",
        engine_registry=registry,
        security_policy=PluginSecurityPolicy(allow_unverified=True),
    )
    manager.scan(load=True)

    assert "mechanical_demo" in registry.specs
    scene = Scene(mode="mechanical_demo", engine_registry=registry)
    record = scene.add_node(
        name="m1",
        kind="mass",
        params={"m": 2.0, "x0": 0.0, "v0": 0.0, "force": 4.0},
    )

    stats = scene.step(0.1)
    probes = scene.assembly.runtime.probes()

    assert stats["steps"] == 1
    assert probes[record.id]["velocity"] == pytest.approx(0.2)
    assert probes[record.id]["position"] == pytest.approx(0.02)
