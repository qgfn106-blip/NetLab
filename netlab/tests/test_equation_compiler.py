"""P3 EquationCompiler 缓存、可复现与失效规则测试。"""

from __future__ import annotations

import copy

from netlab.core.equation import EquationCompiler, EquationContext
from netlab.core.model import Model
from netlab.core.model.templates import build_template


def _rc_model():
    return Model.from_payload(build_template("rc_step")).compile()


def test_compile_is_reproducible_across_compilers() -> None:
    model = _rc_model()
    first = EquationCompiler().compile(model)
    second = EquationCompiler().compile(model)
    assert first.cache_key == second.cache_key
    assert first.program.fingerprint() == second.program.fingerprint()
    assert first.system.to_dict() == second.system.to_dict()
    assert first.manifest()["compiler_version"] == "equation-compiler/1.0.0"


def test_compiler_cache_hit_and_model_invalidation() -> None:
    compiler = EquationCompiler()
    model = _rc_model()
    first = compiler.compile(model)
    again = compiler.compile(model)
    assert again is first
    assert compiler.cache_size == 1

    payload = copy.deepcopy(build_template("rc_step"))
    payload["edges"][1]["params"]["R"] = 2000.0
    changed = Model.from_payload(payload).compile()
    second = compiler.compile(changed)
    assert second.cache_key != first.cache_key
    assert second is not first
    assert first.is_stale_for(changed)
    assert not second.is_stale_for(changed)
    assert compiler.cache_size == 2


def test_context_changes_cache_key_without_mutating_model() -> None:
    compiler = EquationCompiler()
    model = _rc_model()
    dc = compiler.compile(model)
    transient = compiler.compile(
        model,
        context=EquationContext(time=1.0e-4, dt=1.0e-4),
    )
    assert dc.cache_key != transient.cache_key
    assert dc.model_fingerprint == transient.model_fingerprint
    assert dc.variable_count == transient.variable_count


def test_layout_only_change_reuses_compiled_equations() -> None:
    compiler = EquationCompiler()
    payload = copy.deepcopy(build_template("rc_step"))
    payload["nodes"][0]["position"] = {"x": 10.0, "y": 20.0}
    payload["nodes"][0]["appearance"] = {"fill": "#ffffff"}
    first_model = Model.from_payload(payload).compile()
    moved = copy.deepcopy(payload)
    moved["nodes"][0]["position"] = {"x": 900.0, "y": 600.0}
    moved["nodes"][0]["appearance"] = {"fill": "#000000"}
    second_model = Model.from_payload(moved).compile()
    assert first_model.model_fingerprint == second_model.model_fingerprint
    first = compiler.compile(first_model)
    second = compiler.compile(second_model)
    assert second is first
    assert compiler.cache_size == 1


def test_clear_cache() -> None:
    compiler = EquationCompiler()
    compiler.compile(_rc_model())
    assert compiler.cache_size == 1
    compiler.clear_cache()
    assert compiler.cache_size == 0


def test_cache_hit_skips_provider_build() -> None:
    from netlab.core.equation.providers import CircuitEquationProvider

    class CountingProvider:
        def __init__(self) -> None:
            self.inner = CircuitEquationProvider()
            self.name = self.inner.name
            self.calls = 0

        def supports(self, model) -> bool:
            return self.inner.supports(model)

        def build(self, model, context=None):
            self.calls += 1
            return self.inner.build(model, context=context)

    provider = CountingProvider()
    compiler = EquationCompiler(providers=(provider,))
    model = _rc_model()
    first = compiler.compile(model)
    second = compiler.compile(model)
    assert second is first
    assert provider.calls == 1
