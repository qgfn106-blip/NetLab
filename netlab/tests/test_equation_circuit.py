"""P3 电路/信号最小垂直切片测试。"""

from __future__ import annotations

import copy
import math

import pytest

from netlab.core.equation import EquationCompiler, EquationSolveError
from netlab.core.model import Model
from netlab.core.model.templates import build_template


def _model(name: str):
    return Model.from_payload(build_template(name)).compile()


def test_signal_chain_solves_expected_values() -> None:
    compiled = EquationCompiler().compile(_model("signal_chain"))
    assert compiled.provider == "signal-flow"
    assert not compiled.has_errors
    values = compiled.solve().as_dict()
    assert values["signal"] == pytest.approx(4.0)
    assert values["bias"] == pytest.approx(2.0)
    assert values["mixed"] == pytest.approx(9.0)
    assert values["output"] == pytest.approx(27.0)


def test_rc_step_dc_operating_point() -> None:
    compiled = EquationCompiler().compile(_model("rc_step"))
    assert compiled.provider == "circuit-mna"
    values = compiled.solve().as_dict()
    assert values["V(c00000000001)"] == pytest.approx(5.0)
    assert values["V(c00000000002)"] == pytest.approx(5.0)
    assert values["I(d00000000001)"] == pytest.approx(0.0, abs=1.0e-12)


def test_rc_step_backward_euler_transient() -> None:
    compiler = EquationCompiler()
    model = _model("rc_step")
    state: dict[str, float] = {}
    dt = 1.0e-4
    for step in range(40):
        result = compiler.solve_step(
            model, time=(step + 1) * dt, dt=dt, state=state
        )
        state = {"v:d00000000003": result.value("V(c00000000002)")}
    exact = 5.0 * (1.0 - math.exp(-40.0 * dt / 1.0e-3))
    assert state["v:d00000000003"] == pytest.approx(exact, abs=0.03)
    assert state["v:d00000000003"] > 4.8


def test_singular_system_raises() -> None:
    payload = build_template("rc_step")
    payload["edges"] = [edge for edge in payload["edges"] if edge["kind"] != "vsource"]
    payload["edges"] = [edge for edge in payload["edges"] if edge["kind"] != "resistor"]
    compiled = EquationCompiler().compile(Model.from_payload(payload).compile())
    assert not compiled.has_errors
    with pytest.raises(EquationSolveError, match="奇异|病态"):
        compiled.solve()


def test_unsupported_circuit_element_is_diagnosed() -> None:
    payload = build_template("rc_step")
    payload["edges"][1]["kind"] = "diode"
    compiled = EquationCompiler().compile(Model.from_payload(payload).compile())
    assert compiled.has_errors
    assert any(item.code == "unsupported_edge_kind" for item in compiled.errors)
    with pytest.raises(ValueError, match="方程编译存在错误"):
        compiled.solve()
