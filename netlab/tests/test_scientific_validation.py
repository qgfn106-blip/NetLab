"""Independent scientific validation for the circuit equation backend.

All expected values come from validation_references.py, which contains only
closed-form analytic solutions and a separately written numpy MNA reference.
No assertion compares one production solver path against another production
solver path.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from netlab.core.model import Model
from netlab.core.model.templates import build_template
from netlab.tests.validation_references import (
    diode_rectifier_small_signal_transfer,
    equation_residual,
    nodal_ac,
    nodal_dc,
    nodal_transient_backward_euler,
    opamp_ideal_inverting,
    opamp_ideal_non_inverting,
    rc_lowpass_transfer,
    rc_step_highpass,
    rc_step_lowpass,
    rl_step_current,
    rl_step_inductor_voltage,
    rlc_series_step_current,
    rlc_series_step_voltage,
    rlc_series_transfer,
)


REL = 1.0e-8
ABS = 1.0e-10


def _node(node_id: str, name: str, kind: str = "node", *, params=None):
    item = {
        "id": node_id,
        "name": name,
        "kind": kind,
        "position": {"x": 0.0, "y": 0.0},
    }
    if params is not None:
        item["params"] = dict(params)
    return item


def _edge(edge_id: str, name: str, source: str, target: str, kind: str, *, params=None):
    item = {
        "id": edge_id,
        "name": name,
        "source": source,
        "target": target,
        "kind": kind,
        "delay": False,
    }
    if params is not None:
        item["params"] = dict(params)
    return item


def _circuit_payload(nodes, edges, *, integration: str = "backward_euler"):
    return {
        "mode": "circuit",
        "nodes": list(nodes),
        "edges": list(edges),
        "integration": integration,
    }


def _compile(payload):
    compiled = Model.from_payload(payload).compile()
    assert not compiled.has_errors
    return compiled


def _compile_equation(payload):
    compiled = _compile(payload)
    assert compiled.equation_status == "compiled", compiled.equation_status
    return compiled


def _equation_dc(payload):
    compiled = _compile_equation(payload)
    runtime = compiled.create_runtime(backend_preference="equation")
    runtime.initialize()
    result = runtime.step(0.0)
    assert float(result["residual"]) < 1.0e-9
    return result["values"]


def _equation_transient(payload, dt: float, steps: int):
    # 本文件的解析解、MNA 参考与 KCL 断言均按后向欧拉编写；显式固定，
    # 避免默认积分器变化悄悄改变这些对拍测试的语义。
    payload = {**payload, "integration": payload.get("integration") or "backward_euler"}
    compiled = _compile_equation(payload)
    runtime = compiled.create_runtime(backend_preference="equation")
    runtime.initialize()
    history = []
    residuals = []
    for _ in range(steps):
        result = runtime.step(dt)
        history.append(dict(result["values"]))
        residuals.append(float(result["residual"]))
    return history, residuals


def _assert_voltage_trace(values, reference, node_ids, *, rel=REL, abs_tol=ABS):
    for step, item in enumerate(values):
        for node_id in node_ids:
            got = float(item["V(" + node_id + ")"])
            want = float(reference["node_voltages"][step][node_id])
            assert got == pytest.approx(want, rel=rel, abs=abs_tol), (
                "voltage mismatch at step "
                + str(step)
                + " node "
                + node_id
                + ": got "
                + repr(got)
                + " want "
                + repr(want)
            )


def _assert_current_trace(values, reference, edge_ids, *, rel=REL, abs_tol=ABS):
    for step, item in enumerate(values):
        for edge_id in edge_ids:
            got = float(item["I(" + edge_id + ")"])
            want = float(reference["states"][step]["i:" + edge_id])
            assert got == pytest.approx(want, rel=rel, abs=abs_tol), (
                "current mismatch at step "
                + str(step)
                + " edge "
                + edge_id
                + ": got "
                + repr(got)
                + " want "
                + repr(want)
            )


def test_rc_lowpass_step_against_reference_and_analytic() -> None:
    payload = build_template("rc_step")
    dt = 1.0e-4
    steps = 40
    values, residuals = _equation_transient(payload, dt, steps)

    reference = nodal_transient_backward_euler(
        payload["nodes"], payload["edges"], dt=dt, steps=steps
    )
    _assert_voltage_trace(values, reference, ["c00000000001", "c00000000002"])

    first = float(values[0]["V(c00000000002)"])
    assert first == pytest.approx(5.0 * dt / (1000.0 * 1.0e-6 + dt), rel=REL, abs=ABS)

    exact = rc_step_lowpass(steps * dt, 5.0, 1000.0, 1.0e-6)
    final = float(values[-1]["V(c00000000002)"])
    assert final == pytest.approx(exact, rel=1.0e-2, abs=0.03)

    assert max(residuals) < 1.0e-9


def test_rc_highpass_step_and_dc() -> None:
    nodes = [
        _node("src", "src"),
        _node("out", "out"),
        _node("gnd", "gnd", "ground"),
    ]
    edges = [
        _edge(
            "v1",
            "V1",
            "src",
            "gnd",
            "vsource",
            params={"wave": "step", "offset": 0.0, "amplitude": 5.0, "delay": 0.0},
        ),
        _edge("c1", "C1", "src", "out", "capacitor", params={"C": 1.0e-6, "v0": 0.0}),
        _edge("r1", "R1", "out", "gnd", "resistor", params={"R": 1000.0}),
    ]
    payload = _circuit_payload(nodes, edges)
    dc = _equation_dc(payload)
    assert float(dc["V(src)"]) == pytest.approx(5.0, rel=REL, abs=ABS)
    assert float(dc["V(out)"]) == pytest.approx(0.0, rel=REL, abs=1.0e-12)

    dt = 1.0e-5
    steps = 50
    values, residuals = _equation_transient(payload, dt, steps)
    reference = nodal_transient_backward_euler(nodes, edges, dt=dt, steps=steps)
    _assert_voltage_trace(values, reference, ["src", "out"])

    exact = rc_step_highpass(steps * dt, 5.0, 1000.0, 1.0e-6)
    final = float(values[-1]["V(out)"])
    assert final == pytest.approx(exact, rel=1.0e-2, abs=0.02)
    assert max(residuals) < 1.0e-9


def test_rl_step_current_voltage_and_dc() -> None:
    nodes = [
        _node("src", "src"),
        _node("mid", "mid"),
        _node("gnd", "gnd", "ground"),
    ]
    edges = [
        _edge(
            "v1",
            "V1",
            "src",
            "gnd",
            "vsource",
            params={"wave": "step", "offset": 0.0, "amplitude": 5.0, "delay": 0.0},
        ),
        _edge("r1", "R1", "src", "mid", "resistor", params={"R": 100.0}),
        _edge("l1", "L1", "mid", "gnd", "inductor", params={"L": 0.01, "initial": 0.0}),
    ]
    payload = _circuit_payload(nodes, edges)
    dc = _equation_dc(payload)
    assert float(dc["V(mid)"]) == pytest.approx(0.0, rel=REL, abs=1.0e-12)
    assert float(dc["I(l1)"]) == pytest.approx(5.0 / 100.0, rel=REL, abs=ABS)

    dt = 1.0e-6
    steps = 50
    values, residuals = _equation_transient(payload, dt, steps)
    reference = nodal_transient_backward_euler(nodes, edges, dt=dt, steps=steps)
    _assert_voltage_trace(values, reference, ["src", "mid"])
    _assert_current_trace(values, reference, ["l1"])

    exact_current = rl_step_current(steps * dt, 5.0, 100.0, 0.01)
    exact_voltage = rl_step_inductor_voltage(steps * dt, 5.0, 100.0, 0.01)
    assert float(values[-1]["I(l1)"]) == pytest.approx(exact_current, rel=1.0e-2)
    assert float(values[-1]["V(mid)"]) == pytest.approx(exact_voltage, rel=1.0e-2, abs=0.02)
    assert max(residuals) < 1.0e-9


@pytest.mark.parametrize("resistance", [10.0, 20.0, 100.0])
def test_rlc_series_step_against_reference_and_analytic(resistance: float) -> None:
    nodes = [
        _node("src", "src"),
        _node("mid", "mid"),
        _node("out", "out"),
        _node("gnd", "gnd", "ground"),
    ]
    edges = [
        _edge(
            "v1",
            "V1",
            "src",
            "gnd",
            "vsource",
            params={"wave": "step", "offset": 0.0, "amplitude": 1.0, "delay": 0.0},
        ),
        _edge("r1", "R1", "src", "mid", "resistor", params={"R": resistance}),
        _edge("l1", "L1", "mid", "out", "inductor", params={"L": 0.01, "initial": 0.0}),
        _edge("c1", "C1", "out", "gnd", "capacitor", params={"C": 100.0e-6, "v0": 0.0}),
    ]
    payload = _circuit_payload(nodes, edges)
    dt = 1.0e-5
    steps = 300
    values, residuals = _equation_transient(payload, dt, steps)
    reference = nodal_transient_backward_euler(nodes, edges, dt=dt, steps=steps)
    _assert_voltage_trace(values, reference, ["src", "mid", "out"])
    _assert_current_trace(values, reference, ["l1"])

    exact_voltage = rlc_series_step_voltage(steps * dt, 1.0, resistance, 0.01, 100.0e-6)
    exact_current = rlc_series_step_current(steps * dt, 1.0, resistance, 0.01, 100.0e-6)
    assert float(values[-1]["V(out)"]) == pytest.approx(exact_voltage, rel=1.0e-2, abs=1.0e-4)
    assert float(values[-1]["I(l1)"]) == pytest.approx(
        exact_current, rel=2.0e-2, abs=2.0e-5
    )
    assert max(residuals) < 1.0e-9


def test_multinode_ladder_dc() -> None:
    nodes = [
        _node("src", "src"),
        _node("n1", "n1"),
        _node("n2", "n2"),
        _node("n3", "n3"),
        _node("gnd", "gnd", "ground"),
    ]
    edges = [
        _edge("v1", "V1", "src", "gnd", "vsource", params={"wave": "dc", "offset": 10.0}),
        _edge("r1", "R1", "src", "n1", "resistor", params={"R": 1000.0}),
        _edge("r2", "R2", "n1", "n2", "resistor", params={"R": 2000.0}),
        _edge("r3", "R3", "n2", "n3", "resistor", params={"R": 3000.0}),
        _edge("r4", "R4", "n3", "gnd", "resistor", params={"R": 4000.0}),
        _edge("i1", "I1", "n1", "gnd", "isource", params={"wave": "dc", "offset": 1.0e-3}),
    ]
    values = _equation_dc(_circuit_payload(nodes, edges))
    reference = nodal_dc(nodes, edges)
    for node_id in ("src", "n1", "n2", "n3"):
        assert float(values["V(" + node_id + ")"]) == pytest.approx(
            reference["node_voltages"][node_id], rel=REL, abs=ABS
        )
    assert float(values["I(v1)"]) == pytest.approx(
        reference["branch_currents"]["v1"], rel=REL, abs=ABS
    )
    assert float(values["V(n1)"]) == pytest.approx(8.1, rel=REL, abs=ABS)
    assert float(values["V(n2)"]) == pytest.approx(6.3, rel=REL, abs=ABS)
    assert float(values["V(n3)"]) == pytest.approx(3.6, rel=REL, abs=ABS)


def test_multibranch_dc_with_two_sources() -> None:
    nodes = [
        _node("a", "a"),
        _node("b", "b"),
        _node("c", "c"),
        _node("gnd", "gnd", "ground"),
    ]
    edges = [
        _edge("v1", "V1", "a", "gnd", "vsource", params={"wave": "dc", "offset": 12.0}),
        _edge("v2", "V2", "b", "gnd", "vsource", params={"wave": "dc", "offset": 5.0}),
        _edge("r1", "R1", "a", "c", "resistor", params={"R": 1000.0}),
        _edge("r2", "R2", "b", "c", "resistor", params={"R": 2000.0}),
        _edge("r3", "R3", "c", "gnd", "resistor", params={"R": 3000.0}),
        _edge("r4", "R4", "a", "b", "resistor", params={"R": 4000.0}),
    ]
    values = _equation_dc(_circuit_payload(nodes, edges))
    reference = nodal_dc(nodes, edges)
    for node_id in ("a", "b", "c"):
        assert float(values["V(" + node_id + ")"]) == pytest.approx(
            reference["node_voltages"][node_id], rel=REL, abs=ABS
        )
    for edge_id in ("v1", "v2"):
        assert float(values["I(" + edge_id + ")"]) == pytest.approx(
            reference["branch_currents"][edge_id], rel=REL, abs=ABS
        )


def test_two_stage_rc_transient() -> None:
    nodes = [
        _node("src", "src"),
        _node("n1", "n1"),
        _node("n2", "n2"),
        _node("gnd", "gnd", "ground"),
    ]
    edges = [
        _edge(
            "v1",
            "V1",
            "src",
            "gnd",
            "vsource",
            params={"wave": "step", "offset": 0.0, "amplitude": 5.0, "delay": 0.0},
        ),
        _edge("r1", "R1", "src", "n1", "resistor", params={"R": 1000.0}),
        _edge("c1", "C1", "n1", "gnd", "capacitor", params={"C": 1.0e-6, "v0": 0.0}),
        _edge("r2", "R2", "n1", "n2", "resistor", params={"R": 2000.0}),
        _edge("c2", "C2", "n2", "gnd", "capacitor", params={"C": 1.0e-6, "v0": 0.0}),
    ]
    dt = 1.0e-5
    steps = 100
    values, residuals = _equation_transient(_circuit_payload(nodes, edges), dt, steps)
    reference = nodal_transient_backward_euler(nodes, edges, dt=dt, steps=steps)
    _assert_voltage_trace(values, reference, ["src", "n1", "n2"])
    assert float(values[-1]["V(n1)"]) > float(values[-1]["V(n2)"])
    assert max(residuals) < 1.0e-9


def test_rc_charge_balance_kcl() -> None:
    payload = build_template("rc_step")
    dt = 1.0e-4
    values, _ = _equation_transient(payload, dt, 10)
    previous = 0.0
    for item in values:
        voltage = float(item["V(c00000000002)"])
        resistor_current = (5.0 - voltage) / 1000.0
        capacitor_current = 1.0e-6 * (voltage - previous) / dt
        assert resistor_current == pytest.approx(capacitor_current, rel=REL, abs=1.0e-12)
        previous = voltage


def test_rl_branch_equation_and_kcl() -> None:
    nodes = [
        _node("src", "src"),
        _node("mid", "mid"),
        _node("gnd", "gnd", "ground"),
    ]
    edges = [
        _edge(
            "v1",
            "V1",
            "src",
            "gnd",
            "vsource",
            params={"wave": "step", "offset": 0.0, "amplitude": 5.0, "delay": 0.0},
        ),
        _edge("r1", "R1", "src", "mid", "resistor", params={"R": 100.0}),
        _edge("l1", "L1", "mid", "gnd", "inductor", params={"L": 0.01, "initial": 0.0}),
    ]
    dt = 1.0e-6
    values, _ = _equation_transient(_circuit_payload(nodes, edges), dt, 10)
    previous = 0.0
    for item in values:
        voltage = float(item["V(mid)"])
        current = float(item["I(l1)"])
        resistor_current = (5.0 - voltage) / 100.0
        assert resistor_current == pytest.approx(current, rel=REL, abs=1.0e-10)
        induced = 0.01 * (current - previous) / dt
        assert voltage == pytest.approx(induced, rel=REL, abs=1.0e-10)
        previous = current


def test_equation_and_engine_backends_agree_rc() -> None:
    payload = build_template("rc_step")
    payload["integration"] = "backward_euler"
    compiled = _compile(payload)
    equation = compiled.create_runtime(backend_preference="equation")
    engine = compiled.create_runtime(backend_preference="engine")
    equation.initialize()
    engine.initialize()
    dt = 1.0e-4
    for step in range(60):
        equation_result = equation.step(dt)
        engine.step(dt)
        engine_voltages = engine.capture_checkpoint()["solver"]["node_voltages"]
        for node in payload["nodes"]:
            node_id = node["id"]
            if node.get("kind") == "ground":
                continue
            got = float(equation_result["values"]["V(" + node_id + ")"])
            want = float(engine_voltages[node_id])
            assert got == pytest.approx(want, rel=REL, abs=ABS), (
                "backend mismatch at step " + str(step) + " node " + node_id
            )


def test_equation_and_engine_backends_agree_rlc() -> None:
    payload = build_template("rlc_series")
    payload["integration"] = "backward_euler"
    compiled = _compile(payload)
    equation = compiled.create_runtime(backend_preference="equation")
    engine = compiled.create_runtime(backend_preference="engine")
    equation.initialize()
    engine.initialize()
    dt = 1.0e-5
    for step in range(100):
        equation_result = equation.step(dt)
        engine.step(dt)
        engine_voltages = engine.capture_checkpoint()["solver"]["node_voltages"]
        for node in payload["nodes"]:
            node_id = node["id"]
            if node.get("kind") == "ground":
                continue
            got = float(equation_result["values"]["V(" + node_id + ")"])
            want = float(engine_voltages[node_id])
            assert got == pytest.approx(want, rel=REL, abs=ABS), (
                "backend mismatch at step " + str(step) + " node " + node_id
            )


def test_engine_ac_sweep_rc_matches_analytic() -> None:
    payload = build_template("rc_step")
    compiled = _compile(payload)
    runtime = compiled.create_runtime(backend_preference="engine")
    runtime.initialize()
    frequencies = [10.0, 50.0, 159.154943, 1000.0]
    sweep = runtime.ac_sweep(frequencies=frequencies, input_source="V1", probes=["mid"])
    response = sweep["probes"]["mid"]
    for position, frequency in enumerate(frequencies):
        got = complex(float(response["real"][position]), float(response["imag"][position]))
        want = rc_lowpass_transfer(frequency, 1000.0, 1.0e-6)
        assert got == pytest.approx(want, rel=1.0e-9, abs=1.0e-12)


def test_engine_ac_sweep_rlc_matches_analytic() -> None:
    payload = build_template("rlc_series")
    compiled = _compile(payload)
    runtime = compiled.create_runtime(backend_preference="engine")
    runtime.initialize()
    frequencies = [10.0, 50.0, 159.154943, 1000.0, 5000.0]
    sweep = runtime.ac_sweep(frequencies=frequencies, input_source="V1", probes=["out"])
    response = sweep["probes"]["out"]
    for position, frequency in enumerate(frequencies):
        got = complex(float(response["real"][position]), float(response["imag"][position]))
        want = rlc_series_transfer(frequency, 10.0, 0.01, 100.0e-6)
        assert got == pytest.approx(want, rel=1.0e-9, abs=1.0e-12)


def test_equation_ac_sweep_rc_matches_analytic() -> None:
    payload = build_template("rc_step")
    compiled = _compile_equation(payload)
    runtime = compiled.create_runtime(backend_preference="equation")
    runtime.initialize()
    frequencies = [10.0, 50.0, 159.154943, 1000.0]
    sweep = runtime.ac_sweep(frequencies=frequencies, input_source="V1", probes=["mid"])
    assert set(sweep) == {"frequencies", "input", "probes", "operating_point"}
    assert set(sweep["operating_point"]) == {"iterations", "node_voltages"}
    assert "mid" in sweep["operating_point"]["node_voltages"]
    response = sweep["probes"]["mid"]
    for position, frequency in enumerate(frequencies):
        got = complex(float(response["real"][position]), float(response["imag"][position]))
        want = rc_lowpass_transfer(frequency, 1000.0, 1.0e-6)
        assert got == pytest.approx(want, rel=1.0e-9, abs=1.0e-12)


def test_equation_ac_sweep_rlc_matches_analytic() -> None:
    payload = build_template("rlc_series")
    compiled = _compile_equation(payload)
    runtime = compiled.create_runtime(backend_preference="equation")
    runtime.initialize()
    frequencies = [10.0, 50.0, 159.154943, 1000.0, 5000.0]
    sweep = runtime.ac_sweep(frequencies=frequencies, input_source="V1", probes=["out"])
    response = sweep["probes"]["out"]
    for position, frequency in enumerate(frequencies):
        got = complex(float(response["real"][position]), float(response["imag"][position]))
        want = rlc_series_transfer(frequency, 10.0, 0.01, 100.0e-6)
        assert got == pytest.approx(want, rel=1.0e-9, abs=1.0e-12)


def test_equation_operating_point_matches_dc_and_is_non_mutating() -> None:
    payload = build_template("rc_step")
    compiled = _compile_equation(payload)
    runtime = compiled.create_runtime(backend_preference="equation")
    runtime.initialize()
    before = runtime.capture_checkpoint()
    operating_point = runtime.operating_point()
    assert set(operating_point) == {
        "time",
        "node_voltages",
        "elements",
        "iterations",
        "matrix_size",
        "residual",
        "strategies",
        "sparse",
    }
    assert operating_point["node_voltages"] == pytest.approx(
        {"src": 5.0, "mid": 5.0, "gnd": 0.0}, rel=1.0e-9, abs=1.0e-12
    )
    assert runtime.capture_checkpoint() == before


def test_ideal_opamp_inverting_dc() -> None:
    payload = build_template("opamp_inverting")
    for edge in payload["edges"]:
        if edge["name"] == "VIN":
            edge["params"]["wave"] = "dc"
            edge["params"]["offset"] = 0.2
            edge["params"]["amplitude"] = 0.0
    compiled = _compile(payload)
    assert compiled.equation_status == "compiled"

    runtime = compiled.create_runtime(backend_preference="engine")
    runtime.initialize()
    operating = runtime.operating_point()
    node_voltages = operating["node_voltages"]
    assert float(node_voltages["out"]) == pytest.approx(
        opamp_ideal_inverting(0.2, 10_000.0, 100_000.0), rel=2.0e-3, abs=1.0e-3
    )
    assert abs(float(node_voltages["vn"])) < 1.0e-3
    assert float(operating["residual"]) < 1.0e-6


def test_ideal_opamp_non_inverting_dc() -> None:
    nodes = [
        _node("s", "src"),
        _node("vn", "vn"),
        _node("out", "out"),
        _node("gnd", "gnd", "ground"),
    ]
    edges = [
        _edge("v1", "V1", "s", "gnd", "vsource", params={"wave": "dc", "offset": 0.1}),
        _edge("rin", "RIN", "vn", "gnd", "resistor", params={"R": 10_000.0}),
        _edge("rf", "RF", "vn", "out", "resistor", params={"R": 100_000.0}),
        _edge(
            "u1",
            "U1",
            "out",
            "gnd",
            "opamp",
            params={"vp": "s", "vn": "vn", "gain": 1.0e5, "vmax": 15.0},
        ),
        _edge("rl", "RL", "out", "gnd", "resistor", params={"R": 10_000.0}),
    ]
    compiled = _compile(_circuit_payload(nodes, edges))
    assert compiled.equation_status == "compiled"
    runtime = compiled.create_runtime(backend_preference="engine")
    runtime.initialize()
    node_voltages = runtime.operating_point()["node_voltages"]
    assert float(node_voltages["out"]) == pytest.approx(
        opamp_ideal_non_inverting(0.1, 10_000.0, 100_000.0), rel=2.0e-3, abs=1.0e-3
    )
    assert float(node_voltages["vn"]) == pytest.approx(0.1, rel=2.0e-3, abs=1.0e-3)


def test_snapshot_restore_continuity(tmp_path) -> None:
    payload = build_template("rc_step")
    compiled = _compile_equation(payload)
    runtime = compiled.create_runtime(backend_preference="equation")
    runtime.initialize()
    for _ in range(10):
        runtime.step(1.0e-4)

    snapshot_path = tmp_path / "rc_snapshot.json"
    snapshot = runtime.snapshot()
    snapshot.save(snapshot_path)
    assert snapshot_path.exists()

    restored = compiled.create_runtime(backend_preference="equation")
    restored.initialize()
    restored.restore_from_file(snapshot_path)

    for _ in range(10):
        expected = runtime.step(1.0e-4)["values"]
        actual = restored.step(1.0e-4)["values"]
        assert float(actual["V(c00000000002)"]) == pytest.approx(
            float(expected["V(c00000000002)"]), rel=REL, abs=ABS
        )


def test_engine_snapshot_saves_numpy_checkpoint(tmp_path) -> None:
    """Engine checkpoint 内含 numpy 数组时也必须能原子落盘并恢复。"""
    payload = build_template("rc_step")
    compiled = _compile(payload)
    runtime = compiled.create_runtime(backend_preference="engine")
    runtime.initialize()
    for _ in range(5):
        runtime.step(1.0e-4)

    snapshot_path = tmp_path / "engine_snapshot.json"
    runtime.snapshot().save(snapshot_path)
    assert snapshot_path.exists()
    assert "numpy" not in snapshot_path.read_text(encoding="utf-8")

    restored = compiled.create_runtime(backend_preference="engine")
    restored.initialize()
    restored.restore_from_file(snapshot_path)
    restored.step(1.0e-4)


def test_equation_ac_sweep_diode_rectifier_matches_small_signal_reference() -> None:
    """非线性二极管整流电路：AC 在工作点线性化，与独立小信号解析参考对拍。"""
    payload = build_template("diode_rectifier")
    for edge in payload["edges"]:
        if edge["name"] == "V1":
            edge["params"] = {"wave": "dc", "offset": 5.0}
    compiled = _compile_equation(payload)
    runtime = compiled.create_runtime(backend_preference="equation")
    runtime.initialize()
    frequencies = [1.0e-3, 10.0, 1000.0]
    sweep = runtime.ac_sweep(frequencies=frequencies, input_source="V1", probes=["out"])
    response = sweep["probes"]["out"]
    for position, frequency in enumerate(frequencies):
        got = complex(float(response["real"][position]), float(response["imag"][position]))
        want = diode_rectifier_small_signal_transfer(frequency)
        assert got == pytest.approx(want, rel=1.0e-4, abs=1.0e-6)
    # 高频时输出电容将信号旁路到地，幅值应显著下降且相位滞后。
    assert float(response["magnitude"][0]) > 0.99
    assert float(response["magnitude"][-1]) < 0.5
    assert float(response["phase_deg"][-1]) < -45.0
