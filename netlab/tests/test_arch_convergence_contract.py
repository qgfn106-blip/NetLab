"""Batch 2–4 架构收敛契约测试。

覆盖：
- CompiledModel / Compiler 静态契约不加载 Compute 实现（A04/G3）；
- ModelCompiler 是唯一编译入口，方程产物进入编链（A03/A05）；
- Runtime 从 CompiledModel 自建 RuntimeState，不再创建 Scene（A02/G4）；
- 多 Runtime 运行态隔离。
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from netlab.core.compiler import COMPILER_VERSION, ModelCompiler
from netlab.core.model.model import Model
from netlab.core.model.scene import Scene
from netlab.core.model.templates import build_template
from netlab.core.runtime.state import RuntimeState


ROOT = Path(__file__).resolve().parents[2]


def _signal_model() -> Model:
    return Model.from_payload(build_template("signal_chain"))


def _circuit_model() -> Model:
    return Model.from_payload(build_template("rc_step"))


def test_compiled_model_import_does_not_load_compute() -> None:
    """CompiledModel 必须是独立静态产物，不得捎带 Compute 实现。"""
    code = (
        "import sys; import netlab.core.compiler.compiled_model; "
        "bad = sorted(m for m in sys.modules if m.startswith('netlab.core.compute')); "
        "assert not bad, bad"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


def test_model_compiler_is_single_entry_and_deterministic() -> None:
    compiler = ModelCompiler()
    first = compiler.compile(_signal_model())
    second = compiler.compile(_signal_model())
    assert first.fingerprint == second.fingerprint
    assert first.compiler_version == COMPILER_VERSION
    assert first.manifest()["compiler_version"] == COMPILER_VERSION


def test_equation_program_enters_compile_chain_for_signal_and_circuit() -> None:
    signal = ModelCompiler().compile(_signal_model())
    circuit = ModelCompiler().compile(_circuit_model())
    assert signal.equation_program.provider == "signal-flow"
    assert circuit.equation_program.provider == "circuit-mna"
    assert signal.equation_program.structure.variables
    assert circuit.equation_program.structure.variables


def test_runtime_uses_runtime_state_not_scene() -> None:
    runtime = ModelCompiler().compile(_signal_model()).create_runtime()
    try:
        assert isinstance(runtime.state, RuntimeState)
        assert type(runtime.state).__name__ != "Scene"
    finally:
        runtime.dispose()


def test_runtime_instances_do_not_share_runtime_state() -> None:
    compiled = ModelCompiler().compile(_signal_model())
    first = compiled.create_runtime()
    second = compiled.create_runtime()
    try:
        node_id = next(iter(first.state.nodes))
        first.state.nodes[node_id].data["value"] = 123.0
        assert second.state.nodes[node_id].data.get("value") != 123.0
    finally:
        first.dispose()
        second.dispose()


def test_runtime_state_payload_roundtrip() -> None:
    state = RuntimeState.from_payload(
        {"mode": "signal", "integration": "trapezoidal", "nodes": [], "edges": [], "blocks": []}
    )
    payload = state.to_payload(include_state=True)
    assert payload["mode"] == "signal"
    assert payload["nodes"] == []
    assert payload["edges"] == []


def test_scene_model_fingerprint_matches_model_and_ignores_layout() -> None:
    """Scene 兼容入口的模型指纹必须与 Model 一致，且不受 UI 布局变化影响（G2）。"""
    scene = Scene("circuit")
    scene.load_payload(build_template("rc_step"))
    baseline = scene.model_fingerprint()
    assert baseline == Model.from_scene(scene).fingerprint
    node_id = next(iter(scene.nodes))
    scene.nodes[node_id].position = {"x": 999.0, "y": 888.0}
    assert scene.model_fingerprint() == baseline
