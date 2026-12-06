"""A01：EquationProgram 正式执行路径与编译失败诊断测试。"""

from __future__ import annotations

import math

import pytest

from netlab.core.compiler.compiler import ModelCompiler
from netlab.core.compute.assembly import (
    EquationBackendUnavailable,
    create_equation_compute_backend,
)
from netlab.core.model import Model
from netlab.core.model.templates import build_template
from netlab.core.runtime.runtime import Runtime


def _rc_compiled():
    return Model.from_payload(build_template("rc_step")).compile()


def test_model_compile_exposes_formal_equation_program() -> None:
    compiled = _rc_compiled()
    assert compiled.equation_status == "compiled"
    assert compiled.equation_program is not None
    assert not isinstance(compiled.equation_program, dict)
    assert compiled.equation_program.program.variable_names == (
        "V(c00000000001)",
        "V(c00000000002)",
        "I(d00000000001)",
    )


def test_equation_backend_runs_rc_transient_from_program() -> None:
    compiled = _rc_compiled()
    backend = create_equation_compute_backend(compiled)
    backend.initialize(compiled)

    first = backend.step(1.0e-4)
    second = backend.step(1.0e-4)
    third = backend.step(1.0e-4)

    assert first["residual"] < 1.0e-12
    assert second["residual"] < 1.0e-12
    assert "V(c00000000002)" in third["values"]
    # RC 阶跃：τ = R*C = 1ms，后向欧拉在 0.3ms 的数值解应与解析解同量级。
    assert third["values"]["V(c00000000002)"] == pytest.approx(
        5.0 * (1.0 - math.exp(-0.3)), rel=0.08
    )
    assert backend.diagnostics()["program"]


def test_runtime_accepts_equation_backend_and_executes_it() -> None:
    compiled = _rc_compiled()
    backend = create_equation_compute_backend(compiled)
    runtime = Runtime(compiled, backend=backend)
    runtime.initialize()
    runtime.step(1.0e-4)
    assert runtime.backend is backend


def test_runtime_defaults_to_equation_ir_for_supported_model() -> None:
    """直接 Runtime(compiled) 时，能力范围内的模型默认走 Equation IR。"""
    compiled = _rc_compiled()
    runtime = Runtime(compiled)
    assert type(runtime.backend).__name__ == "EquationComputeBackend"
    runtime.initialize()
    stats = runtime.step(1.0e-4)
    assert stats["values"]["V(c00000000002)"] > 0.0
    assert runtime.backend.diagnostics()["program"]


def test_signal_chain_runs_on_equation_ir_by_default() -> None:
    compiled = Model.from_payload(build_template("signal_chain")).compile()
    assert compiled.equation_status == "compiled"
    runtime = Runtime(compiled)
    assert type(runtime.backend).__name__ == "EquationComputeBackend"
    stats = runtime.step(1.0)
    assert stats["values"]["output"] == pytest.approx(27.0)


def test_runtime_falls_back_to_professional_engine_for_unsupported_model() -> None:
    compiled = Model.from_payload(build_template("diode_rectifier")).compile()
    assert compiled.equation_status == "unsupported"
    runtime = Runtime(compiled)
    assert type(runtime.backend).__name__ == "EngineComputeBackend"


def test_equation_compile_exception_becomes_formal_failure_diagnostic() -> None:
    class FailingEquationCompiler:
        def compile(self, model, *, solver_options=None):
            raise RuntimeError("provider exploded")

    compiler = ModelCompiler()
    compiler._equation_compiler = FailingEquationCompiler()
    compiled = compiler.compile(Model.from_payload(build_template("rc_step")))

    assert compiled.equation_status == "failed"
    assert compiled.has_errors is True
    assert compiled.equation_program is not None
    assert not isinstance(compiled.equation_program, dict)
    errors = compiled.equation_errors
    assert errors
    assert errors[0].code == "equation_compile_exception"
    with pytest.raises(EquationBackendUnavailable):
        create_equation_compute_backend(compiled)
