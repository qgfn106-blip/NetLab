"""R31/P11-07：并网逆变器平均/开关模型长步长性能冒烟。"""

from __future__ import annotations

import pytest
import threading
import time
from pathlib import Path

from netlab.core.compute.simulation import Simulation
from netlab.core.model.project import load_project, project_scene_payload

ROOT = Path(__file__).resolve().parent / "fixtures" / "projects"

pytestmark = [
    # R04-14：该文件做长步长性能冒烟，墙钟阈值对并发负载敏感；标记为串行/资源
    # 密集型，并在 xdist 下固定到同一 group，避免与其它负载并发导致假阳性。
    pytest.mark.serial,
    pytest.mark.resource_intensive,
    pytest.mark.xdist_group(name="grid_performance"),
]


def _run(
    project_name: str, duration: float, dt: float
) -> tuple[int, int, float, float]:
    project = load_project(ROOT / project_name)
    sim = Simulation()
    try:
        sim.load_scene(project_scene_payload(project))
        wall_started = time.perf_counter()
        cpu_started = time.process_time()
        report = sim.precompute(duration, dt=dt)
        wall_elapsed = time.perf_counter() - wall_started
        cpu_elapsed = time.process_time() - cpu_started
        assert report["error"] is None
        assert report["last_time"] >= duration - 2.0 * dt
        return report["steps"], report["frames"], wall_elapsed, cpu_elapsed
    finally:
        sim.shutdown()


def test_grid_performance_smoke() -> None:
    # 用 CPU 时间而不是墙钟判定计算量：共享 CI runner 的调度/并发抖动会把
    # 墙钟放大数倍（实测同一计算墙钟可到 84s、CPU 仅约 7s），这不是产品退化。
    # 墙钟值仅保留在失败信息里辅助定位。
    avg_steps, avg_frames, avg_wall, avg_cpu = _run(
        "grid_inverter_avg.netlab", 0.005, 1.0e-6
    )
    assert avg_steps == 5000
    assert avg_frames == 5000
    assert (
        avg_cpu < 30.0
    ), f"平均模型 CPU 超阈值：{avg_cpu:.3f}s（墙钟 {avg_wall:.3f}s）"

    sw_steps, sw_frames, sw_wall, sw_cpu = _run(
        "grid_inverter_switch.netlab", 0.002, 1.0e-6
    )
    assert sw_steps == 2000
    assert sw_frames == 2000
    assert sw_cpu < 45.0, f"开关模型 CPU 超阈值：{sw_cpu:.3f}s（墙钟 {sw_wall:.3f}s）"


def test_precompute_can_be_cancelled() -> None:
    project = load_project(ROOT / "grid_inverter_avg.netlab")
    sim = Simulation()
    result: list[dict] = []
    try:
        sim.load_scene(project_scene_payload(project))
        thread = threading.Thread(
            target=lambda: result.append(sim.precompute(0.02, dt=1.0e-6))
        )
        thread.start()
        time.sleep(0.05)
        sim.cancel_precompute()
        thread.join(timeout=10.0)
        assert not thread.is_alive()
        assert result and result[0]["cancelled"] is True
        assert result[0]["steps"] < 20000
    finally:
        sim.shutdown()
