"""P3 电路/信号最小垂直切片测试。"""

from __future__ import annotations

import copy
import math

import pytest

from netlab.core.compute.assembly import create_equation_compute_backend
from netlab.core.equation import EquationCompiler, EquationSolveError
from netlab.core.model import Model
from netlab.core.model.scene import Scene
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


def test_equation_backend_honors_integration_methods() -> None:
    """R04-01 回归：Equation 后端必须按编译期 integration 选择积分器。"""
    exact = 5.0 * (1.0 - math.exp(-1.0))
    dt = 1.0e-4
    steps = round(1.0e-3 / dt)
    errors: dict[str, float] = {}
    for method in ("backward_euler", "trapezoidal", "gear2"):
        payload = build_template("rc_step")
        payload["integration"] = method
        compiled = Model.from_payload(payload).compile()
        assert compiled.integration == method
        backend = create_equation_compute_backend(compiled)
        backend.initialize(compiled)
        stats = None
        for _ in range(steps):
            stats = backend.step(dt)
        assert stats is not None
        value = float(stats["values"]["V(c00000000002)"])
        errors[method] = abs(value - exact)
    assert errors["backward_euler"] > 0.05
    assert errors["trapezoidal"] < 0.01
    assert errors["gear2"] < 0.01


def test_equation_backend_rlc_trapezoidal_matches_analytic() -> None:
    """R04-01 回归：电感支路也必须按梯形法正确更新历史量。"""
    from netlab.tests.evals.eval_helpers import rlc_step_analytic

    payload = build_template("rlc_series")
    for edge in payload["edges"]:
        if edge.get("name") == "V1":
            edge["params"] = {
                "wave": "step",
                "offset": 0.0,
                "amplitude": 1.0,
                "delay": 0.0,
            }
    payload["integration"] = "trapezoidal"
    compiled = Model.from_payload(payload).compile()
    backend = create_equation_compute_backend(compiled)
    backend.initialize(compiled)
    stats = None
    for _ in range(500):
        stats = backend.step(2.0e-6)
    assert stats is not None
    value = float(stats["values"]["V(c10000000003)"])
    assert value == pytest.approx(rlc_step_analytic(1.0e-3), abs=1.0e-6)


def test_equation_gear2_resets_history_on_dt_change() -> None:
    """R04 复审：Gear2 变步长必须丢弃旧步长历史，与 legacy 引擎一致。"""
    payload = build_template("rc_step")
    payload["integration"] = "gear2"
    compiled = Model.from_payload(payload).compile()
    backend = create_equation_compute_backend(compiled)
    backend.initialize(compiled)
    for _ in range(3):
        backend.step(1.0e-4)
    assert backend._history_dt == pytest.approx(1.0e-4)
    backend._state_values["v1:d00000000003"] = 1.0
    backend._state_values["v2:d00000000003"] = 2.0
    backend._prepare_history(2.0e-4)
    assert backend._history_dt == pytest.approx(2.0e-4)
    assert not any(key.startswith("v1:") for key in backend._state_values)
    assert not any(key.startswith("v2:") for key in backend._state_values)


@pytest.mark.parametrize("template", ["rc_step", "rlc_series"])
@pytest.mark.parametrize("method", ["backward_euler", "trapezoidal", "gear2"])
def test_equation_backend_matches_legacy_engine_for_all_integrations(
    template: str, method: str
) -> None:
    """双积分实现交叉对拍：Equation 后端与 legacy Engine 逐节点一致。"""
    payload = build_template(template)
    payload["integration"] = method
    compiled = Model.from_payload(payload).compile()
    backend = create_equation_compute_backend(compiled)
    backend.initialize(compiled)

    scene = Scene("circuit")
    scene.load_payload(build_template(template))
    scene.set_integration(method)
    engine = scene.ensure_engine()

    if template == "rc_step":
        dt, steps = 1.0e-4, 10
    else:
        dt, steps = 1.0e-5, 200
    stats = None
    for _ in range(steps):
        stats = backend.step(dt)
        engine.step(dt)
    assert stats is not None
    for node in scene.nodes.values():
        if node.name == "gnd":
            continue
        key = f"V({node.id})"
        assert float(stats["values"][key]) == pytest.approx(
            float(node.data.get("voltage", 0.0)), abs=1.0e-9
        )


def test_unsupported_circuit_element_is_diagnosed() -> None:
    payload = build_template("rc_step")
    payload["edges"][1]["kind"] = "unknown_circuit_part"
    compiled = EquationCompiler().compile(Model.from_payload(payload).compile())
    assert compiled.has_errors
    assert any(item.code == "unsupported_edge_kind" for item in compiled.errors)
    with pytest.raises(ValueError, match="方程编译存在错误"):
        compiled.solve()
