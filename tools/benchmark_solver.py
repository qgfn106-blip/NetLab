"""NetLab solver performance benchmark: EquationComputeBackend vs legacy engine.

Usage:
    python tools/benchmark_solver.py [--repeat N] [--steps N] [--dt S]
    python tools/benchmark_solver.py --output reports/benchmark_solver.json

The script prints one JSON document to stdout (and optionally writes it to --output).
All test circuits use backward Euler so the equation backend and legacy engine solve
the same discretized equations.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path
from typing import Any, Callable

from netlab.core.model.model import Model
from netlab.core.model.templates import build_template
from netlab.core.runtime.runtime import RuntimeSnapshot


DEFAULT_TEMPLATES = "rc_step,rlc_series,rc_ladder_8"
BACKENDS = ("equation", "engine")


def _median_ms(fn: Callable[[], Any], repeat: int, batch: int = 1) -> float:
    samples = []
    for _ in range(max(1, repeat)):
        started = time.perf_counter()
        for _ in range(batch):
            fn()
        samples.append((time.perf_counter() - started) * 1000.0 / batch)
    return round(statistics.median(samples), 6)


def _rc_ladder_payload(sections: int) -> dict[str, Any]:
    nodes = [
        {"id": "gnd", "name": "gnd", "kind": "ground", "position": {"x": 0, "y": 200}},
        {"id": "src", "name": "src", "kind": "node", "position": {"x": -200, "y": 0}},
    ]
    edges = [
        {
            "id": "v1",
            "name": "V1",
            "source": "src",
            "target": "gnd",
            "kind": "vsource",
            "delay": False,
            "params": {"wave": "step", "offset": 0.0, "amplitude": 5.0, "delay": 0.0},
        }
    ]
    previous = "src"
    for index in range(sections):
        node_id = "n" + str(index)
        nodes.append(
            {
                "id": node_id,
                "name": "n" + str(index + 1),
                "kind": "node",
                "position": {"x": index * 100, "y": 0},
            }
        )
        edges.append(
            {
                "id": "r" + str(index),
                "name": "R" + str(index + 1),
                "source": previous,
                "target": node_id,
                "kind": "resistor",
                "delay": False,
                "params": {"R": 1000.0},
            }
        )
        edges.append(
            {
                "id": "c" + str(index),
                "name": "C" + str(index + 1),
                "source": node_id,
                "target": "gnd",
                "kind": "capacitor",
                "delay": False,
                "params": {"C": 1.0e-6, "v0": 0.0},
            }
        )
        previous = node_id
    return {"mode": "circuit", "nodes": nodes, "edges": edges}


def _payload_for(template: str) -> dict[str, Any]:
    if template.startswith("rc_ladder_"):
        payload = _rc_ladder_payload(int(template.rsplit("_", 1)[1]))
    else:
        payload = build_template(template)
    payload["integration"] = "backward_euler"
    return payload


def _node_and_edge_maps(payload: dict[str, Any]) -> tuple[dict[str, str], dict[str, str]]:
    nodes = {node["name"]: node["id"] for node in payload.get("nodes", [])}
    edges = {edge["name"]: edge["id"] for edge in payload.get("edges", [])}
    return nodes, edges


def _source_name(payload: dict[str, Any]) -> str:
    for edge in payload.get("edges", []):
        if edge.get("kind") in ("vsource", "isource"):
            return str(edge["name"])
    raise ValueError("benchmark circuit has no independent source")


def _make_runtime(compiled: Any, backend: str) -> Any:
    runtime = compiled.create_runtime(backend_preference=backend)
    runtime.initialize()
    return runtime


def _size_info(payload: dict[str, Any], compiled: Any) -> dict[str, Any]:
    program = getattr(compiled, "equation_program", None)
    return {
        "nodes": len(payload.get("nodes", [])),
        "edges": len(payload.get("edges", [])),
        "components": len(getattr(compiled, "components", []) or []),
        "equation_status": getattr(compiled, "equation_status", None),
        "equation_variables": getattr(program, "variable_count", None),
        "equations": getattr(program, "equation_count", None),
        "equation_constraints": len(getattr(getattr(program, "program", None), "constraints", []) or []),
    }


def _measure_backend(compiled: Any, backend: str, args: argparse.Namespace) -> dict[str, Any]:
    result: dict[str, Any] = {"backend": backend}

    def create_only() -> None:
        runtime = compiled.create_runtime(backend_preference=backend)
        runtime.dispose()

    def create_and_initialize() -> None:
        runtime = compiled.create_runtime(backend_preference=backend)
        runtime.initialize()
        runtime.dispose()

    warm = compiled.create_runtime(backend_preference=backend)
    warm.initialize()
    warm.dispose()
    result["runtime_create_median_ms"] = _median_ms(create_only, args.repeat)
    result["runtime_create_and_initialize_median_ms"] = _median_ms(create_and_initialize, args.repeat)

    runtime = _make_runtime(compiled, backend)
    try:
        result["backend_stats"] = runtime.stats()
        result["ac_sweep_supported"] = hasattr(runtime, "ac_sweep")
        for _ in range(min(args.warmup, args.steps)):
            runtime.step(args.dt)
        started = time.perf_counter()
        for _ in range(args.steps):
            runtime.step(args.dt)
        elapsed = time.perf_counter() - started
        result["step_mean_us"] = round(elapsed / max(1, args.steps) * 1e6, 6)
        result["step_total_ms"] = round(elapsed * 1000.0, 6)
        result["steps"] = args.steps
        result["dt"] = args.dt
    finally:
        runtime.dispose()

    tracemalloc.start()
    runtime = _make_runtime(compiled, backend)
    try:
        for _ in range(args.steps):
            runtime.step(args.dt)
        current, peak = tracemalloc.get_traced_memory()
        result["step_loop_memory_current_kb"] = round(current / 1024.0, 3)
        result["step_loop_memory_peak_kb"] = round(peak / 1024.0, 3)
    finally:
        runtime.dispose()
        tracemalloc.stop()

    result["snapshot"] = _measure_snapshot(compiled, backend, args)
    return result


def _checkpoints_equal(left: Any, right: Any) -> bool:
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(
            _checkpoints_equal(left[key], right[key]) for key in left
        )
    if isinstance(left, (list, tuple)) and isinstance(right, (list, tuple)):
        return len(left) == len(right) and all(
            _checkpoints_equal(one, two) for one, two in zip(left, right)
        )
    try:
        import numpy as np
    except Exception:
        np = None
    if np is not None and (isinstance(left, np.ndarray) or isinstance(right, np.ndarray)):
        left_array = np.asarray(left)
        right_array = np.asarray(right)
        return left_array.shape == right_array.shape and bool(
            np.array_equal(left_array, right_array, equal_nan=True)
        )
    if isinstance(left, float) and isinstance(right, float):
        return left == right or (left != left and right != right)
    return left == right


def _measure_snapshot(compiled: Any, backend: str, args: argparse.Namespace) -> dict[str, Any]:
    info: dict[str, Any] = {}
    runtime = _make_runtime(compiled, backend)
    try:
        for _ in range(min(max(args.warmup, 1), args.steps)):
            runtime.step(args.dt)
        snapshot = runtime.snapshot()
        expected_checkpoint = runtime.capture_checkpoint()
        info["snapshot_create_median_ms"] = _median_ms(lambda: runtime.snapshot(), 3)
        info["snapshot_restore_median_ms"] = _median_ms(
            lambda: runtime.restore(snapshot), max(3, args.repeat // 2)
        )

        with tempfile.TemporaryDirectory(prefix="netlab-bench-snapshot-") as temp_dir:
            snapshot_path = Path(temp_dir) / "snapshot.json"
            try:
                info["snapshot_save_median_ms"] = _median_ms(lambda: snapshot.save(snapshot_path), 3)
                info["snapshot_file_bytes"] = snapshot_path.stat().st_size
                info["snapshot_load_median_ms"] = _median_ms(
                    lambda: RuntimeSnapshot.load(snapshot_path), 3
                )
            except Exception as error:
                info["snapshot_file_error"] = type(error).__name__ + ": " + str(error)

            fresh = _make_runtime(compiled, backend)
            try:
                fresh.restore(snapshot)
                actual_checkpoint = fresh.capture_checkpoint()
                info["restore_state_matches_snapshot"] = _checkpoints_equal(
                    actual_checkpoint, expected_checkpoint
                )
            except Exception as error:
                info["restore_state_matches_snapshot"] = False
                info["restore_state_error"] = type(error).__name__ + ": " + str(error)
            finally:
                fresh.dispose()
    except Exception as error:
        info["error"] = type(error).__name__ + ": " + str(error)
    finally:
        runtime.dispose()
    return info


def _measure_ac_sweep(compiled: Any, payload: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    info: dict[str, Any] = {"supported": False}
    runtime = _make_runtime(compiled, "engine")
    try:
        if not hasattr(runtime, "ac_sweep"):
            info["error"] = "engine runtime has no ac_sweep"
            return info
        points = max(2, args.ac_points)
        frequencies = [10.0 ** (4.0 * index / (points - 1)) for index in range(points)]
        probe_names = [
            str(node["name"])
            for node in payload.get("nodes", [])
            if node.get("kind") != "ground"
        ]
        source = _source_name(payload)
        sweep = runtime.ac_sweep(frequencies, input_source=source, probes=probe_names)
        sweep_ms = _median_ms(
            lambda: runtime.ac_sweep(frequencies, input_source=source, probes=probe_names),
            max(1, min(args.repeat, 5)),
        )
        info.update(
            {
                "supported": True,
                "input_source": source,
                "probes": probe_names,
                "points": len(sweep.get("frequencies", [])),
                "sweep_ms": sweep_ms,
                "frequency_min_hz": frequencies[0],
                "frequency_max_hz": frequencies[-1],
            }
        )
    except Exception as error:
        info["error"] = type(error).__name__ + ": " + str(error)
    finally:
        runtime.dispose()
    return info


def _compare_backends(compiled: Any, payload: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    node_map, edge_map = _node_and_edge_maps(payload)
    equation_runtime = _make_runtime(compiled, "equation")
    engine_runtime = _make_runtime(compiled, "engine")
    max_node_diff = 0.0
    max_current_diff = 0.0
    max_residual = 0.0
    node_probes_compared = 0
    current_probes_compared = 0
    steps = max(1, args.compare_steps)
    try:
        for _ in range(steps):
            equation_step = equation_runtime.step(args.dt)
            engine_runtime.step(args.dt)
            values = equation_step.get("values", {})
            max_residual = max(max_residual, abs(float(equation_step.get("residual", 0.0))))
            probes = engine_runtime.probes()

            for name, node_id in node_map.items():
                key = "n:" + name + ":voltage"
                if key not in probes:
                    continue
                got = float(probes[key])
                want_key = "V(" + node_id + ")"
                if want_key not in values:
                    continue
                want = float(values[want_key])
                max_node_diff = max(max_node_diff, abs(got - want))
                node_probes_compared += 1

            for name, edge_id in edge_map.items():
                key = "e:" + name + ":current"
                want_key = "I(" + edge_id + ")"
                if key not in probes or want_key not in values:
                    continue
                got = float(probes[key])
                want = float(values[want_key])
                max_current_diff = max(max_current_diff, abs(got - want))
                current_probes_compared += 1
    finally:
        equation_runtime.dispose()
        engine_runtime.dispose()
    return {
        "steps": steps,
        "dt": args.dt,
        "max_abs_node_voltage_diff": max_node_diff,
        "max_abs_element_current_diff": max_current_diff,
        "max_abs_equation_residual": max_residual,
        "node_probes_compared": node_probes_compared,
        "current_probes_compared": current_probes_compared,
    }


def _measure_scenario(template: str, args: argparse.Namespace) -> dict[str, Any]:
    payload = _payload_for(template)
    compiled = Model.from_payload(payload).compile()
    result: dict[str, Any] = {"template": template, "size": _size_info(payload, compiled)}
    result["compile_median_ms"] = _median_ms(
        lambda: Model.from_payload(payload).compile(), args.repeat
    )
    result["backends"] = {}
    for backend in BACKENDS:
        result["backends"][backend] = _measure_backend(compiled, backend, args)
    result["ac_sweep"] = _measure_ac_sweep(compiled, payload, args)
    engine_stats = result["backends"]["engine"].get("backend_stats", {})
    if engine_stats.get("kind") == "circuit":
        result["comparison_engine_vs_equation"] = _compare_backends(compiled, payload, args)
    else:
        result["comparison_engine_vs_equation"] = {
            "skipped": "engine backend kind is not circuit: " + str(engine_stats.get("kind"))
        }
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark EquationComputeBackend against the legacy engine.")
    parser.add_argument("--templates", default=DEFAULT_TEMPLATES, help="Comma-separated template names")
    parser.add_argument("--repeat", type=int, default=10, help="Repeat count for short operations")
    parser.add_argument("--steps", type=int, default=1000, help="Transient steps per timing sample")
    parser.add_argument("--warmup", type=int, default=20, help="Warm-up steps before timing")
    parser.add_argument("--dt", type=float, default=1.0e-5, help="Transient time step in seconds")
    parser.add_argument("--compare-steps", type=int, default=100, help="Steps for equation-vs-engine comparison")
    parser.add_argument("--ac-points", type=int, default=41, help="AC sweep frequency points")
    parser.add_argument("--output", default="", help="Optional JSON output file")
    args = parser.parse_args(argv)

    templates = [item.strip() for item in args.templates.split(",") if item.strip()]
    report = {
        "python": sys.version.split()[0],
        "config": {
            "templates": templates,
            "repeat": args.repeat,
            "steps": args.steps,
            "warmup": args.warmup,
            "dt": args.dt,
            "compare_steps": args.compare_steps,
            "ac_points": args.ac_points,
        },
        "scenarios": [_measure_scenario(template, args) for template in templates],
    }
    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(text)
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(text + chr(10), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
