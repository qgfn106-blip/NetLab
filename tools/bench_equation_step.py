# -*- coding: utf-8 -*-
"""R04-20：Equation 后端「每步重新编译」性能基准（可复跑）。

背景：EquationComputeBackend._solve() 每一步都用 (time, dt, state) 构造
EquationContext 并重新调用 EquationCompiler.compile()；EquationContext.fingerprint()
包含 time/dt/state，因此缓存键每步都不同、无法命中编译器缓存。本基准量化
「每步编译 + 组装 + 求解」的耗时分布，作为后续缓存/预编译优化的对照基线，
不设 CI 硬阈值（避免不同机器抖动造成假阳性）。

用法：
    python tools/bench_equation_step.py            # 打印 JSON
    python tools/bench_equation_step.py --out f.json
"""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
import platform
import statistics
import subprocess
import sys
import time
import tracemalloc
from typing import Any

from netlab.core.compute.assembly import EquationComputeBackend
from netlab.core.model.model import Model
from netlab.core.model.templates import build_template

UNIT = "ms"


def _dist(samples: list[float]) -> dict[str, Any]:
    n = len(samples)
    ordered = sorted(samples)

    def pct(p: float) -> float:
        if not ordered:
            return 0.0
        idx = min(
            len(ordered) - 1, max(0, int(round((p / 100.0) * (len(ordered) - 1))))
        )
        return ordered[idx]

    return {
        "n": n,
        "samples": n,
        "p50": statistics.median(ordered) if ordered else 0.0,
        "p95": pct(95.0),
        "min": ordered[0] if ordered else 0.0,
        "max": ordered[-1] if ordered else 0.0,
        "mean": statistics.fmean(ordered) if ordered else 0.0,
        "stdev": statistics.pstdev(ordered) if n > 1 else 0.0,
        "unit": UNIT,
    }


def _rss_mb() -> float:
    """峰值 RSS（MiB）；Windows 无 resource 模块，返回 0 并在 meta 中标注。"""
    try:
        if sys.platform.startswith("win"):
            return 0.0
        import resource

        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
    except Exception:
        return 0.0


def _git_commit() -> str | None:
    try:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, text=True, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        return None


def _netlab_version() -> str | None:
    try:
        return importlib.metadata.version("netlab")
    except Exception:
        return None


def _dependency_versions() -> dict[str, str | None]:
    versions: dict[str, str | None] = {}
    for name in ("numpy", "scipy"):
        try:
            versions[name] = importlib.metadata.version(name)
        except Exception:
            versions[name] = None
    return versions


def bench_equation_step(
    steps: int = 20,
    warmup: int = 3,
    dt: float = 1.0e-4,
    template: str = "rc_step",
) -> dict[str, Any]:
    steps = max(1, int(steps))
    warmup = max(0, int(warmup))
    compiled = Model.from_payload(build_template(template)).compile()
    backend = EquationComputeBackend(compiled)
    backend._seed_transient_state()
    for _ in range(warmup):
        backend._time += dt
        backend._solve(dt=dt)
    compiler = backend._equation_compiler
    step_samples: list[float] = []
    compile_samples: list[float] = []
    tracemalloc.start()
    rss_before = _rss_mb()
    for _ in range(steps):
        backend._time += dt
        t0 = time.perf_counter()
        backend._solve(dt=dt)
        step_samples.append((time.perf_counter() - t0) * 1000.0)
        # 单独测量下一步的编译耗时（与 _solve 内部同一编译器/上下文）。
        ctx = backend._context(dt)
        t1 = time.perf_counter()
        compiler.compile(backend._compiled, context=ctx)
        compile_samples.append((time.perf_counter() - t1) * 1000.0)
    peak = tracemalloc.get_traced_memory()[1] / (1024.0 * 1024.0)
    tracemalloc.stop()
    rss_after = _rss_mb()
    return {
        "status": "PASS",
        "template": template,
        "dt": dt,
        "steps": steps,
        "timing": _dist(step_samples),
        "compile_timing": _dist(compile_samples),
        "memory": {
            "tracemalloc_peak_mb": peak,
            "rss_before_mb": rss_before,
            "rss_after_mb": rss_after,
            "rss_delta_mb": rss_after - rss_before,
        },
        "meta": {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "git_commit": _git_commit(),
            "netlab_version": _netlab_version(),
            "python": platform.python_version(),
            "python_implementation": platform.python_implementation(),
            "dependencies": _dependency_versions(),
            "cpu_count": os.cpu_count(),
            "processor": platform.processor(),
            "machine": platform.machine(),
            "platform": platform.platform(),
            "rss_supported": not sys.platform.startswith("win"),
            "rss_note": (
                "Windows 无 resource 模块，rss_* 为 0；请使用 tracemalloc_peak_mb"
                if sys.platform.startswith("win")
                else ""
            ),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Equation 后端每步编译性能基准")
    parser.add_argument("--steps", type=int, default=20)
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--dt", type=float, default=1.0e-4)
    parser.add_argument("--template", default="rc_step")
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    row = bench_equation_step(args.steps, args.warmup, args.dt, args.template)
    text = json.dumps(row, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
