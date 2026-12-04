"""Model / CompiledModel / Runtime 三层边界与生命周期契约。

覆盖任务要求：Model 深层不可变且无运行态、CompiledModel 独立静态编译产物、
Runtime 由 CompiledModel 创建且多实例隔离、快照带指纹校验、旧 Scene/Engine
入口仍可用。
"""
from __future__ import annotations

import copy
import json
from collections.abc import Mapping
from pathlib import Path

import pytest

from netlab.core.common.limits import ComputeError, ValidationError
from netlab.core.model.compiled_model import COMPILER_VERSION, CompiledModel, compile_model
from netlab.core.model.instance_model import EdgeDesc, FrozenMapping, FrozenSequence
from netlab.core.model.model import Model
from netlab.core.model.runtime import Runtime, RuntimeSnapshot
from netlab.core.model.scene import Scene
from netlab.core.model.templates import build_template


def _signal_model() -> Model:
    return Model.from_payload(build_template("signal_chain"))


def _circuit_model() -> Model:
    return Model.from_payload(build_template("rc_step"))


def test_model_deeply_immutable_serializable_and_no_runtime_state() -> None:
    payload = build_template("signal_chain")
    model = Model.from_payload(payload)

    assert isinstance(model, Model)
    assert model == Model.from_payload(model.to_payload())
    assert model.fingerprint == Model.from_payload(model.to_payload()).fingerprint
    assert model.deep_copy() == model
    assert model.deep_copy() is not model
    copied = copy.deepcopy(model)
    assert copied == model
    assert isinstance(copied.nodes[0].params, Mapping)
    assert not isinstance(copied.nodes[0].params, dict)

    node = model.nodes[0]
    assert isinstance(node.params, Mapping)
    assert not isinstance(node.params, dict)
    assert not hasattr(node, "state")
    assert not hasattr(node, "inputs")
    with pytest.raises(TypeError):
        node.params["gain"] = 1.0  # type: ignore[index]
    nested = model.nodes[2].params
    assert isinstance(nested["weights"], Mapping)
    with pytest.raises(TypeError):
        nested["weights"]["x"] = 1  # type: ignore[index]


def test_model_from_scene_excludes_state_and_inputs() -> None:
    scene = Scene("signal")
    scene.load_payload(build_template("signal_chain"))
    record = scene.nodes["a00000000003"]
    record.state = {"internal": 3.0}
    record.inputs = {"in": {"voltage": 2.0}}

    model = Model.from_scene(scene)
    dumped = model.to_payload()
    for node in dumped["nodes"]:
        assert "state" not in node
        assert "inputs" not in node

    clean = Scene("signal")
    clean.load_payload(build_template("signal_chain"))
    assert model.fingerprint == Model.from_scene(clean).fingerprint


def test_compiled_model_is_deterministic_static_artifact() -> None:
    model = _signal_model()
    first = compile_model(model)
    second = compile_model(model)

    assert isinstance(first, CompiledModel)
    assert first is not model
    assert first is not second
    assert first.fingerprint == second.fingerprint
    assert first.model_fingerprint == model.fingerprint
    assert first.compiler_version == COMPILER_VERSION
    assert isinstance(first.node_index, Mapping)
    assert isinstance(first.execution_payload(), Mapping)
    assert not hasattr(first, "scene_payload")
    assert isinstance(first.blocks, FrozenSequence)
    assert isinstance(first.node_index, FrozenMapping)
    assert isinstance(first.equation_structure, FrozenMapping)
    assert first.node_index["a00000000003"] == 2
    assert len(first.components) == len(model.nodes) + len(model.edges)
    assert first.order == ("a00000000001", "a00000000002", "a00000000003", "a00000000004")
    assert first.equation_structure["method"] == "signal_flow"
    assert first.diagnostics == ()
    # 编译产物只含静态描述：payload 的节点不带 state/inputs
    for node in first.to_payload()["nodes"]:
        assert "state" not in node
        assert "inputs" not in node


def test_compiled_model_changes_when_model_changes() -> None:
    model = _signal_model()
    payload = model.to_payload()
    payload["nodes"][3]["params"]["gain"] = 2.5
    changed = Model.from_payload(payload)
    assert compile_model(model).fingerprint != compile_model(changed).fingerprint
    assert compile_model(model).model_fingerprint != compile_model(changed).model_fingerprint


def test_model_fingerprint_ignores_presentation_only_fields() -> None:
    payload = build_template("signal_chain")
    base = Model.from_payload(payload)

    styled = copy.deepcopy(payload)
    styled["nodes"][0]["position"] = {"x": 123.0, "y": 456.0}
    styled["nodes"][0]["size"] = {"width": 80.0, "height": 40.0}
    styled["nodes"][0]["appearance"] = {"fill": "#ffffff", "stroke": "#000000"}
    for edge in styled.get("edges", []):
        edge["route"] = "orthogonal"
        edge["waypoints"] = [{"x": 1.0, "y": 2.0}]
        edge["anchors"] = {"source": {"x": 1.0, "y": 2.0}}
        edge["layout"] = {"lane": 2}
        edge["appearance"] = {"stroke": "#ff0000"}
    styled_model = Model.from_payload(styled)

    assert styled_model.fingerprint == base.fingerprint
    assert styled_model.to_payload()["nodes"][0]["position"] == {"x": 123.0, "y": 456.0}

    behavior = copy.deepcopy(payload)
    behavior["nodes"][3]["params"]["gain"] = 2.5
    assert Model.from_payload(behavior).fingerprint != base.fingerprint


def test_runtime_instances_are_isolated_and_have_lifecycle() -> None:
    compiled = compile_model(_signal_model())
    first = compiled.create_runtime()
    second = compiled.create_runtime()

    assert isinstance(first, Runtime)
    assert first is not compiled
    assert first is not second
    assert first.scene is not second.scene
    assert first.engine is not second.engine

    first.step(0.001)
    assert first.generation == 1
    assert second.generation == 0

    snapshot = first.snapshot()
    assert isinstance(snapshot, RuntimeSnapshot)
    assert snapshot.model_fingerprint == compiled.model_fingerprint
    assert snapshot.compiled_fingerprint == compiled.fingerprint
    first.step(0.001)
    assert first.generation == 2
    first.restore(snapshot)
    assert first.generation == 1

    second.dispose()
    assert second.disposed is True
    with pytest.raises(RuntimeError):
        second.step(0.001)


def test_runtime_snapshot_checksum_and_version_are_verified() -> None:
    compiled = compile_model(_signal_model())
    runtime = compiled.create_runtime()
    runtime.step(0.001)
    snapshot = runtime.snapshot()
    json.dumps(snapshot.to_payload())

    tampered = snapshot.to_payload()
    tampered["generation"] = 99
    altered = RuntimeSnapshot.from_payload(tampered)
    with pytest.raises(ValidationError):
        altered.verify(
            model_fingerprint=compiled.model_fingerprint,
            compiled_fingerprint=compiled.fingerprint,
            mode=compiled.mode,
        )

    stale = snapshot.to_payload()
    stale["version"] = "runtime-snapshot/0.9"
    with pytest.raises(ValidationError):
        RuntimeSnapshot.from_payload(stale).verify(
            model_fingerprint=compiled.model_fingerprint,
            compiled_fingerprint=compiled.fingerprint,
            mode=compiled.mode,
        )

    missing_checksum = snapshot.to_payload()
    missing_checksum.pop("checksum")
    with pytest.raises(ValidationError):
        RuntimeSnapshot.from_payload(missing_checksum)

    missing_version = snapshot.to_payload()
    missing_version.pop("version")
    with pytest.raises(ValidationError):
        RuntimeSnapshot.from_payload(missing_version)


def test_runtime_snapshot_persists_to_disk(tmp_path: Path) -> None:
    """Runtime 快照可原子持久化并跨 Runtime 实例恢复。"""
    compiled = compile_model(_signal_model())
    runtime = compiled.create_runtime()
    runtime.step(0.001)
    snapshot = runtime.snapshot()
    path = runtime.save_snapshot(tmp_path / "snapshots" / "runtime.json")

    assert path.exists()
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["format"] == "netlab-runtime-snapshot-file/1"
    assert payload["snapshot"]["checksum"] == snapshot.checksum
    assert [item.name for item in path.parent.iterdir()] == [path.name]

    loaded = RuntimeSnapshot.load(path)
    assert loaded.checksum == snapshot.checksum
    assert loaded.generation == snapshot.generation
    restored = compiled.create_runtime()
    restored.restore_from_file(path)
    assert restored.generation == 1
    assert restored.snapshot().state == snapshot.state


def test_model_and_compiled_cache_keys_are_stable() -> None:
    model = _signal_model()
    compiled = compile_model(model)
    assert model.cache_key == model.fingerprint
    assert compiled.cache_key == compiled.fingerprint
    assert model.cache_key == Model.from_payload(model.to_payload()).cache_key


def test_runtime_snapshot_rejects_incompatible_model() -> None:
    model = _signal_model()
    compiled = compile_model(model)
    runtime = compiled.create_runtime()
    runtime.step(0.001)
    snapshot = runtime.snapshot()

    payload = model.to_payload()
    payload["nodes"][3]["params"]["gain"] = 9.0
    other = compile_model(Model.from_payload(payload)).create_runtime()
    with pytest.raises(ValidationError):
        other.restore(snapshot)


def test_scene_assembly_exposes_three_distinct_layers_and_real_step() -> None:
    scene = Scene("signal")
    scene.load_payload(build_template("signal_chain"))
    assembly = scene.assembly

    assert isinstance(assembly.model, Model)
    assert isinstance(assembly.compiled, CompiledModel)
    assert isinstance(assembly.runtime, Runtime)
    assert assembly.model is not assembly.compiled
    assert assembly.model is not assembly.runtime
    assert assembly.compiled is not assembly.runtime
    assert scene.ensure_engine() is assembly.runtime.engine

    stats = scene.step(0.001)
    assert stats["time"] == pytest.approx(0.001)
    assert assembly.runtime.generation == 1


def test_circuit_compile_and_runtime_execute() -> None:
    model = _circuit_model()
    compiled = compile_model(model)
    assert compiled.mode == "circuit"
    assert compiled.dof_layout
    assert compiled.equation_structure["method"] == "modified_nodal_analysis"
    runtime = compiled.create_runtime()
    runtime.step(1.0e-4)
    assert runtime.stats()
    assert runtime.generation == 1
    assert runtime.compiled is compiled


def test_model_payload_rejects_non_mapping_entries_and_edge_pins_are_frozen() -> None:
    payload = build_template("signal_chain")
    payload["nodes"] = [{"id": "x"}]
    payload["nodes"].append("not-a-node")
    with pytest.raises(ValidationError):
        Model.from_payload(payload)

    bad_blocks = build_template("signal_chain")
    bad_blocks["blocks"] = {"not": "a list"}
    with pytest.raises(ValidationError):
        Model.from_payload(bad_blocks)

    edge = EdgeDesc.from_payload(
        {
            "id": "e1",
            "name": "e1",
            "source": "a",
            "target": "b",
            "kind": "wire",
            "source_pin": {"nested": {"port": 1}},
        }
    )
    assert isinstance(edge.source_pin, FrozenMapping)
    with pytest.raises(TypeError):
        edge.source_pin["nested"]["port"] = 2


def test_runtime_instances_from_same_initial_state_are_state_isolated() -> None:
    compiled = compile_model(_signal_model())
    node_id = compiled.nodes[0].id
    initial = {"nodes": {node_id: {"data": {"voltage": 9.0}, "state": {"probe": 1.0}}}, "time": 0.0}
    first = compiled.create_runtime(initial_state=initial)
    second = compiled.create_runtime(initial_state=initial)

    assert first.scene is not second.scene
    assert first.scene.nodes[node_id].data["voltage"] == pytest.approx(9.0)
    assert second.scene.nodes[node_id].data["voltage"] == pytest.approx(9.0)
    first.scene.nodes[node_id].data["voltage"] = 7.0
    first.scene.nodes[node_id].state["probe"] = 2.0
    assert second.scene.nodes[node_id].data["voltage"] == pytest.approx(9.0)
    assert second.scene.nodes[node_id].state["probe"] == pytest.approx(1.0)
    first.step(0.001)
    assert second.generation == 0


def test_runtime_snapshot_restores_component_state_and_clock() -> None:
    compiled = compile_model(_signal_model())
    runtime = compiled.create_runtime()
    node_id = compiled.nodes[0].id
    runtime.import_component_state(
        {"nodes": {node_id: {"data": {"voltage": 5.0}, "state": {"probe": 3.0}, "inputs": {}}}, "time": 2.0}
    )
    runtime.step(0.5)
    snapshot = runtime.snapshot()
    assert snapshot.state["clock"] == pytest.approx(2.5)
    assert runtime.component_state(node_id)["state"]["probe"] == pytest.approx(3.0)

    runtime.import_component_state({"nodes": {node_id: {"state": {"probe": 99.0}}}, "time": 9.0})
    runtime.restore(snapshot)
    assert runtime.scene.clock.time == pytest.approx(2.5)
    assert runtime.component_state(node_id)["state"]["probe"] == pytest.approx(3.0)


def test_runtime_does_not_share_records_with_source_scene() -> None:
    scene = Scene("signal")
    scene.load_payload(build_template("signal_chain"))
    runtime = scene.assembly.runtime
    node_id = "a00000000003"
    before = runtime.scene.nodes[node_id].data.get("voltage")
    scene.nodes[node_id].data["voltage"] = 123.0
    assert runtime.scene.nodes[node_id].data.get("voltage") == before
    scene.step(0.001)
    assert scene.nodes[node_id].data.get("voltage") != 123.0


def test_runtime_component_state_exports_and_rejects_bad_payloads() -> None:
    compiled = compile_model(_circuit_model())
    runtime = compiled.create_runtime()
    node_ids = {node.id for node in compiled.nodes}

    runtime.step(0.001)
    assert set(runtime.component_states) == node_ids

    exported = runtime.export_component_state()
    assert set(exported["nodes"]) == node_ids
    assert exported["time"] == pytest.approx(0.001)

    with pytest.raises(KeyError, match="未知节点"):
        runtime.component_state("missing")
    with pytest.raises(TypeError):
        runtime.import_component_state([1])  # type: ignore[arg-type]

    runtime.import_component_state({})
    first_node = sorted(node_ids)[0]
    runtime.import_component_state(
        {
            "nodes": {
                first_node: {"data": {}, "state": {}, "inputs": {}},
                "missing": {"data": {}},
                "bad": 1,
            },
            "edges": {"missing": {"state": {}}, "bad": 1},
        }
    )


def test_scene_checkpoint_and_runtime_snapshot_share_serializable_contract() -> None:
    scene = Scene("signal")
    scene.load_payload(build_template("signal_chain"))
    runtime = scene.assembly.runtime

    checkpoint = scene.capture_checkpoint()
    assert "engine" not in checkpoint
    assert checkpoint["kind"] == "scene-checkpoint"
    assert checkpoint["version"] == "scene-checkpoint/1.0"
    assert checkpoint["mode"] == "signal"
    assert checkpoint["model_fingerprint"] == scene.model_fingerprint()
    assert checkpoint["scene_fingerprint"]
    assert checkpoint["checksum"]
    assert isinstance(checkpoint["state"], dict)

    snapshot = runtime.snapshot()
    payload = snapshot.to_payload()
    from netlab.plugin_api.v1 import RuntimeSnapshot as PluginRuntimeSnapshot

    plugin_payload = PluginRuntimeSnapshot(
        mode="signal", state={}, scene_fingerprint="fp"
    ).to_payload()
    common = {"version", "mode", "model_fingerprint", "state", "checksum"}
    assert common <= set(payload)
    assert {"mode", "model_fingerprint", "state", "checksum"} <= set(plugin_payload)
    assert set(checkpoint) - {"kind", "compiled_fingerprint", "generation"} <= set(payload)

    tampered = dict(checkpoint)
    tampered["checksum"] = "0" * 64
    from netlab.core.common.limits import ValidationError

    with pytest.raises(ValidationError, match="校验和"):
        scene.restore_checkpoint(tampered)


def test_runtime_copies_block_instances_for_state_isolation(monkeypatch) -> None:
    from netlab.core.model import engine_registry

    monkeypatch.setattr(engine_registry, "create_engine", lambda mode, scene: object())

    class _MutableBlock:
        def __init__(self) -> None:
            self.state = {"count": 0}

    shared = {"b": _MutableBlock()}
    compiled = _signal_model().compile()
    first = compiled.create_runtime(block_instances=shared)
    second = compiled.create_runtime(block_instances=shared)
    assert first._scene.block_instances["b"] is not shared["b"]
    assert second._scene.block_instances["b"] is not shared["b"]
    assert first._scene.block_instances["b"] is not second._scene.block_instances["b"]
    first._scene.block_instances["b"].state["count"] = 7
    assert second._scene.block_instances["b"].state["count"] == 0
    assert shared["b"].state["count"] == 0


def test_runtime_snapshot_rejects_non_mapping_state() -> None:
    runtime = compile_model(_signal_model()).create_runtime()
    payload = runtime.snapshot().to_payload()
    payload["state"] = [1]
    with pytest.raises(ValidationError, match="state 必须是 Mapping"):
        RuntimeSnapshot.from_payload(payload)


def _reordered_signal_model() -> Model:
    payload = build_template("signal_chain")
    payload["nodes"] = list(reversed(payload["nodes"]))
    return Model.from_payload(payload)


def test_runtime_consumes_compiled_order_not_scene_insertion_order() -> None:
    model = _reordered_signal_model()
    compiled = model.compile()

    # 声明顺序被反转，但计划顺序必须仍是拓扑序。
    assert tuple(node.id for node in model.nodes) != compiled.order
    assert set(compiled.order) == {
        "a00000000001",
        "a00000000002",
        "a00000000003",
        "a00000000004",
    }
    assert compiled.order[-1] == "a00000000004"

    runtime = compiled.create_runtime()
    assert runtime.engine.execution_plan is compiled
    assert tuple(runtime.engine.node_map) == compiled.order

    # 篡改计划必须让 Runtime 在装配期失败，而不是静默按场景重排。
    tampered = copy.copy(compiled)
    object.__setattr__(tampered, "order", compiled.order[:-1])
    with pytest.raises(ComputeError, match="编译计划与场景节点不一致"):
        tampered.create_runtime()


def test_compiled_order_ignores_delayed_and_disabled_edges() -> None:
    def payload(*, delay: bool, enabled: bool) -> dict:
        return {
            "mode": "signal",
            "nodes": [
                {"id": "n1", "name": "a", "kind": "manual"},
                {"id": "n2", "name": "b", "kind": "manual"},
            ],
            "edges": [
                {
                    "id": "e1",
                    "name": "ab",
                    "source": "n1",
                    "target": "n2",
                    "kind": "scale",
                    "delay": delay,
                    "enabled": enabled,
                    "params": {"gain": 1.0},
                },
                {
                    "id": "e2",
                    "name": "ba",
                    "source": "n2",
                    "target": "n1",
                    "kind": "scale",
                    "delay": False,
                    "enabled": enabled,
                    "params": {"gain": 1.0},
                },
            ],
        }

    delayed = Model.from_payload(payload(delay=True, enabled=True)).compile()
    assert delayed.diagnostics == ()
    assert set(delayed.order) == {"n1", "n2"}

    disabled = Model.from_payload(payload(delay=False, enabled=False)).compile()
    assert disabled.diagnostics == ()
    assert disabled.adjacency == {"n1": [], "n2": []}


def test_circuit_physical_loop_is_not_reported_as_topology_cycle() -> None:
    payload = {
        "mode": "circuit",
        "nodes": [
            {"id": "c1", "name": "a", "kind": "node"},
            {"id": "c2", "name": "b", "kind": "node"},
            {"id": "c3", "name": "gnd", "kind": "ground"},
        ],
        "edges": [
            {
                "id": "d1",
                "name": "G1",
                "source": "c1",
                "target": "c2",
                "kind": "vcvs",
                "params": {"gain": 2.0},
            },
            {
                "id": "d2",
                "name": "G2",
                "source": "c2",
                "target": "c1",
                "kind": "vcvs",
                "params": {"gain": 2.0},
            },
        ],
    }
    compiled = Model.from_payload(payload).compile()
    assert not any(item.code == "cycle_detected" for item in compiled.diagnostics)
    assert compiled.order == ("c1", "c2", "c3")


def test_recorder_can_sample_runtime_without_touching_compiled_model() -> None:
    """Recorder 采样只需 Runtime 的 time/probes 公共接口，不读取编译层内部。"""
    from netlab.core.compute.simulation import Recorder

    compiled = compile_model(_signal_model())
    runtime = compiled.create_runtime()
    recorder = Recorder(capacity=4)

    runtime.step(0.001)
    probes = runtime.probes()
    recorder.push(runtime.time, probes)

    assert probes and "n:output:voltage" in probes
    frames = recorder.snapshot()["frames"]
    assert len(frames) == 1
    assert frames[0]["t"] == pytest.approx(0.001)
    assert frames[0]["v"] == probes
    # 录制器只拿到普通字典/浮点值，不持有 Model/CompiledModel。
    assert all(not hasattr(value, "compile") for value in frames[0]["v"].values())
