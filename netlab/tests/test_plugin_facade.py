from __future__ import annotations

import pytest

from netlab.core.common.limits import ValidationError
from netlab.core.model.plugin_facade import PluginFacade, PluginFacadeError


def test_facade_rejects_undeclared_capability() -> None:
    facade = PluginFacade("com.example.demo", ["compute"])
    with pytest.raises(PluginFacadeError, match="未在 manifest 声明能力"):
        facade.register_analysis_spec(object())


def test_facade_stages_declared_registrations() -> None:
    staged: list[tuple[str, object]] = []
    facade = PluginFacade(
        "com.example.demo",
        ["analysis", "data_io"],
        sink=lambda capability, spec: staged.append((capability, spec)),
    )
    spec = object()
    facade.register_analysis_spec(spec)
    facade.register_data_format(spec)
    assert facade.registrations == [("analysis", spec), ("data_io", spec)]
    assert staged == [("analysis", spec), ("data_io", spec)]


def test_facade_compiled_summary_has_no_runtime_state() -> None:
    class Compiled:
        mode = "signal"
        integration = "euler"
        solve_algebraic = False
        order = ("a", "b")
        nodes = (object(), object())
        edges = (object(),)
        components = (object(), object(), object())
        equation_structure = {"variable_count": 2}
        fingerprint = "abc"
        model_fingerprint = "def"
        generation = 7
        state = {"secret": 1}

    summary = PluginFacade("com.example.demo", [], compiled=Compiled()).read_compiled_summary()
    assert summary == {
        "mode": "signal",
        "integration": "euler",
        "solve_algebraic": False,
        "order": ["a", "b"],
        "node_count": 2,
        "edge_count": 1,
        "component_count": 3,
        "variable_count": 2,
        "fingerprint": "abc",
        "model_fingerprint": "def",
    }
    assert "state" not in summary and "generation" not in summary


def test_facade_parameter_write_is_whitelisted() -> None:
    writes: list[tuple[str, float]] = []
    facade = PluginFacade(
        "com.example.demo",
        [],
        parameters={"gain": 1.0},
        writable_parameters=["gain"],
        parameter_writer=lambda name, value: writes.append((name, value)),
    )
    facade.write_parameter("gain", 2.5)
    assert writes == [("gain", 2.5)]
    with pytest.raises(ValidationError, match="不在可写白名单"):
        facade.write_parameter("secret_gain", 3.0)


def test_facade_read_probe_and_missing_probe() -> None:
    facade = PluginFacade("com.example.demo", [], probes={"out": 1.25})
    assert facade.read_probe("out") == 1.25
    with pytest.raises(PluginFacadeError, match="不存在"):
        facade.read_probe("missing")
