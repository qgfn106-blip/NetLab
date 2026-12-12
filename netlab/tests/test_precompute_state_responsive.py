# -*- coding: utf-8 -*-
"""R04-06：预计算执行期间 /api/state 快速返回（snapshot 不被预计算锁阻塞）。

回归背景：precompute() 全程持有 self.lock，旧版 snapshot() 无条件取锁，导致
GET /api/state 在整段预计算（秒级）内阻塞。修复后预计算开始时缓存进入前快照，
运行期间 snapshot() 直接返回该缓存，不取 self.lock。
"""
from __future__ import annotations

import threading
import time
from pathlib import Path

from netlab.core.compute.simulation import Simulation
from netlab.core.model.project import load_project, project_scene_payload

ROOT = Path(__file__).resolve().parent / "fixtures" / "projects"


def test_snapshot_is_responsive_during_precompute() -> None:
    project = load_project(ROOT / "grid_inverter_avg.netlab")
    sim = Simulation()
    try:
        sim.load_scene(project_scene_payload(project))
        assert set(sim.snapshot()) == {"scene", "sim", "limits"}

        result: list[dict] = []
        thread = threading.Thread(
            target=lambda: result.append(sim.precompute(0.01, dt=1.0e-6))
        )
        thread.start()

        # 等预计算进入 running（此时 self.lock 已被预计算线程长期持有）。
        deadline = time.perf_counter() + 15.0
        while time.perf_counter() < deadline and thread.is_alive():
            if sim.precompute_progress().get("status") == "running":
                break
            time.sleep(0.005)
        assert (
            sim.precompute_progress().get("status") == "running"
        ), "预计算未进入 running"

        # 预计算运行期间 snapshot 必须走缓存分支，不得调用需要 self.lock 的
        # _snapshot_payload_locked。用锁路径探针替代墙钟阈值，避免共享 CI
        # 负载造成的假阳性；结构上证明“没有被预计算主锁阻塞”。
        original_payload = sim._snapshot_payload_locked
        locked_calls = {"count": 0}

        def _unexpected_locked_payload() -> dict:
            locked_calls["count"] += 1
            raise AssertionError("snapshot 在预计算期间走了 self.lock 路径")

        probes = 0
        sim._snapshot_payload_locked = _unexpected_locked_payload  # type: ignore[method-assign]
        try:
            while thread.is_alive() and probes < 25:
                snap = sim.snapshot()
                assert set(snap) == {"scene", "sim", "limits"}
                probes += 1
                time.sleep(0.005)
        finally:
            sim._snapshot_payload_locked = original_payload  # type: ignore[method-assign]

        # 主动取消，避免跑完整段（本用例只验证快照响应性，不测吞吐）。
        sim.cancel_precompute()
        thread.join(timeout=15.0)
        assert not thread.is_alive()

        assert probes >= 3, f"预计算太快，采样点不足：{probes}"
        assert locked_calls["count"] == 0, "snapshot 在预计算期间调用了需要主锁的路径"
    finally:
        sim.shutdown()
