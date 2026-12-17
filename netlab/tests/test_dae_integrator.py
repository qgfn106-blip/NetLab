"""DaeIntegrator 的启动步与历史滚动契约测试。"""

from __future__ import annotations

import pytest

from netlab.core.compute.dae import DaeIntegrator


def test_first_step_falls_back_to_backward_euler():
    integrator = DaeIntegrator(method="trapezoidal", variable_names=("x",))
    integrator.reset({"x": 1.0})
    alpha, beta = integrator.coefficients(0.1)["x"]
    assert alpha == pytest.approx(10.0)
    assert beta == pytest.approx(-10.0)


def test_trapezoidal_uses_previous_derivative_after_first_step():
    integrator = DaeIntegrator(method="trapezoidal", variable_names=("x",))
    integrator.reset({"x": 1.0})
    integrator.advance({"x": 2.0}, 0.1)
    alpha, beta = integrator.coefficients(0.1)["x"]
    assert alpha == pytest.approx(20.0)
    assert beta == pytest.approx(-50.0)  # -2*x_prev/dt - xdot_prev = -20 - 10


def test_gear2_uses_two_step_history_and_resets_on_dt_change():
    integrator = DaeIntegrator(method="gear2", variable_names=("x",))
    integrator.reset({"x": 0.0})
    integrator.advance({"x": 1.0}, 0.1)
    integrator.advance({"x": 2.0}, 0.1)
    alpha, beta = integrator.coefficients(0.1)["x"]
    assert alpha == pytest.approx(15.0)
    assert beta == pytest.approx(-35.0)
    # dt 变化后一条历史不再可用：回到 BE 启动
    alpha, beta = integrator.coefficients(0.05)["x"]
    assert alpha == pytest.approx(20.0)
    assert beta == pytest.approx(-40.0)


def test_capture_restore_roundtrip():
    integrator = DaeIntegrator(method="gear2", variable_names=("x",))
    integrator.reset({"x": 0.0})
    integrator.advance({"x": 1.0}, 0.1)
    snapshot = integrator.capture()
    other = DaeIntegrator(variable_names=("x",))
    other.restore(snapshot)
    assert other.coefficients(0.1) == integrator.coefficients(0.1)
    assert other.capture() == snapshot
