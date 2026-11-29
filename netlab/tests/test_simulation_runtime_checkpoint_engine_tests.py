"""批次补测：CircuitEngine / BlockRuntime 就地恢复（同一 Engine）覆盖。

- CircuitEngine：预计算中途失败后，必须就地恢复同一 CircuitEngine 实例，
  且 state/solution 回滚到预计算前；_frame_times / last sample / recorder 一致。
- BlockRuntime：capture/restore checkpoint 往返恢复 behavior state 与时间。
"""

from __future__ import annotations

import pytest

from netlab.core.common.limits import ValidationError
from netlab.core.compute.simulation import Simulation
from netlab.core.model.blocks import BlockDef, BlockRuntime
from netlab.core.model.scene import Scene


def _rc_scene() -> Scene:
    scene = Scene("circuit")
    gnd = scene.add_node(name="gnd", kind="ground")
    n1 = scene.add_node(name="n1", kind="node")
    scene.add_edge(name="V1", source=n1.id, target=gnd.id, kind="vsource",
                   params={"wave": "dc", "offset": 5.0, "amplitude": 0.0})
    scene.add_edge(name="R1", source=n1.id, target=gnd.id, kind="resistor", params={"R": 1000.0})
    scene.add_edge(name="C1", source=n1.id, target=gnd.id, kind="capacitor", params={"C": 1.0e-6})
    return scene


def test_precompute_failure_restores_same_circuit_engine_and_fields() -> None:
    sim = Simulation(_rc_scene())
    sim.config.dt = 1.0e-4
    sim.step_once(1)
    engine_before = sim.scene.ensure_engine()
    before_state = sim.scene.capture_checkpoint()["state"]
    old_time = sim.time
    old_frames = list(sim.recorder.frames)
    old_ft = list(sim._frame_times)
    old_lst = sim._last_sample_time

    original = sim.scene.step
    calls = {"n": 0}

    def fail_after_first(dt, deadline=None):
        calls["n"] += 1
        if calls["n"] > 1:
            raise RuntimeError("precompute boom")
        return original(dt, deadline=deadline)

    sim.scene.step = fail_after_first  # type: ignore[method-assign]
    result = sim.precompute(duration=1.0e-3, dt=1.0e-4, sample_every=1)

    assert result["error"] and "precompute boom" in result["error"]
    assert sim.scene.ensure_engine() is engine_before, "CircuitEngine 必须就地恢复同一实例（不得重建）"
    after_cp = sim.scene.capture_checkpoint()
    # 新契约：检查点是可序列化字典，不携带活引擎对象；引擎身份由 Scene 自身保证。
    assert "engine" not in after_cp
    assert after_cp["version"] == "scene-checkpoint/1.0"
    assert after_cp["mode"] == "circuit"
    assert after_cp["model_fingerprint"] == sim.scene.model_fingerprint()
    assert after_cp["checksum"]
    assert repr(after_cp["state"]) == repr(before_state), "CircuitEngine state/solution 应回滚到预计算前"
    assert sim.time == pytest.approx(old_time)
    assert list(sim._frame_times) == old_ft
    assert sim._last_sample_time == old_lst
    assert list(sim.recorder.frames) == old_frames


def test_scene_restore_checkpoint_across_engine_rebuild() -> None:
    scene = _rc_scene()
    sim = Simulation(scene)
    sim.config.dt = 1.0e-4
    sim.step_once(10)
    checkpoint = scene.capture_checkpoint()
    engine_before = scene.ensure_engine()
    before = scene.probes()
    before_time = scene.clock.time

    sim.step_once(10)
    assert scene.clock.time != pytest.approx(before_time)
    scene._dirty = True
    engine_after = scene.ensure_engine()
    assert engine_after is not engine_before

    scene.restore_checkpoint(checkpoint)

    assert scene.ensure_engine() is engine_after
    assert repr(engine_after.capture_checkpoint()) == repr(checkpoint["state"])
    assert scene.clock.time == pytest.approx(before_time)
    after = scene.probes()
    assert after.keys() == before.keys()
    for key, value in before.items():
        assert after[key] == pytest.approx(value)


def test_scene_restore_checkpoint_rejects_model_change() -> None:
    scene = _rc_scene()
    sim = Simulation(scene)
    sim.config.dt = 1.0e-4
    sim.step_once(10)
    checkpoint = scene.capture_checkpoint()
    resistor = next(edge for edge in scene.edges.values() if edge.name == "R1")
    resistor.params["R"] = 2000.0

    with pytest.raises(ValidationError, match="模型指纹"):
        scene.restore_checkpoint(checkpoint)


def test_block_runtime_capture_restore_roundtrip() -> None:
    block = BlockDef(
        id="abcd1234", name="B", mode="signal", description="",
        nodes=[], edges=[], ports=[], metadata={"behavior": {"kind": "gain", "gain": 2.0}},
    )
    runtime = BlockRuntime(block, None)  # behavior-only，无内部场景
    runtime._behavior_state = {"x": 1.0}
    runtime._behavior_time = 0.5
    checkpoint = runtime.capture_checkpoint()
    runtime._behavior_state = {"x": 9.0}
    runtime._behavior_time = 2.0
    runtime.restore_checkpoint(checkpoint)
    assert runtime._behavior_state == {"x": 1.0}
    assert runtime._behavior_time == 0.5
