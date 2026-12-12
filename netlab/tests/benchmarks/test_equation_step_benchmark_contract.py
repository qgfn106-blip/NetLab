# -*- coding: utf-8 -*-
"""R04-20：Equation 每步编译基准契约（可复跑、结构完整、数值 > 0）。"""
from __future__ import annotations

from tools import bench_equation_step as bench


def test_equation_step_benchmark_reports_distribution() -> None:
    row = bench.bench_equation_step(steps=5, warmup=1)
    assert row["status"] == "PASS"
    assert row["steps"] == 5
    timing = row["timing"]
    for key in ("p50", "p95", "min", "max", "n", "samples", "mean", "stdev", "unit"):
        assert key in timing
    assert timing["n"] == 5
    assert timing["p50"] > 0
    compile_timing = row["compile_timing"]
    for key in ("p50", "p95", "n", "unit"):
        assert key in compile_timing
    assert compile_timing["p50"] > 0
    for key in ("tracemalloc_peak_mb", "rss_before_mb", "rss_after_mb", "rss_delta_mb"):
        assert key in row["memory"]
