"""NetLab 核心链路性能基线（编译 / Runtime 创建 / 步进）。

用法：python tools/benchmark_core.py [--repeat N] [--steps N]
输出 JSON，不写额外文件；在目标 worktree 根目录运行。
"""
from __future__ import annotations

import argparse
import json
import statistics
import time

from netlab.core.model.model import Model
from netlab.core.model.templates import build_template


def _median_ms(fn, repeat, batch=1):
    samples = []
    for _ in range(repeat):
        started = time.process_time()
        for _ in range(batch):
            fn()
        samples.append((time.process_time() - started) * 1000.0 / batch)
    return round(statistics.median(samples), 4)


def _measure(template, repeat, steps):
    payload = build_template(template)
    model = Model.from_payload(payload)
    compiled = model.compile()
    runtime = compiled.create_runtime()
    runtime.initialize()

    compile_ms = _median_ms(lambda: Model.from_payload(payload).compile(), repeat, batch=20)
    create_ms = _median_ms(lambda: compiled.create_runtime(), repeat, batch=100)

    started = time.process_time()
    for _ in range(steps):
        runtime.step()
    elapsed = time.process_time() - started
    step_us = round(elapsed / steps * 1e6, 3)
    result = {
        "template": template,
        "components": len(compiled.components),
        "fingerprint": compiled.fingerprint[:16],
        "compile_median_ms": compile_ms,
        "create_runtime_median_ms": create_ms,
        "step_mean_us": step_us,
        "steps": steps,
    }
    runtime.dispose()
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat", type=int, default=20)
    parser.add_argument("--steps", type=int, default=2000)
    args = parser.parse_args()
    results = [_measure("rc_step", args.repeat, args.steps), _measure("signal_chain", args.repeat, args.steps)]
    print(json.dumps({"python": __import__("sys").version.split()[0], "results": results}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
