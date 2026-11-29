"""B3 R2：graph.py 依赖收敛到 core.common（clock/fields/profiling），不再顶层 import compute 实现。

注：全域「import netlab.core.model.graph 完全不加载 compute.*」要等 R3–R5 把 scene→scene_engines
链路收敛后才可达成（当前 netlab/__init__ 会 import scene，scene→scene_engines→compute.*）。
本批（R2）只保证 graph.py 自身对这三个模块的依赖边已被切断，改用 core.common 的同一对象（身份相等）。
"""
from __future__ import annotations

import ast
from pathlib import Path

import netlab.core.common.clock as c
import netlab.core.common.fields as f
import netlab.core.common.profiling as p
import netlab.core.model.graph as g

_MODS = ("compute.clock", "compute.fields", "compute.profiling")


def _top_level_compute_imports(path: str) -> set[str]:
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in tree.body:  # 只看模块顶层 import
        if isinstance(node, ast.ImportFrom) and node.module:
            for name in _MODS:
                if node.module.endswith(name):
                    found.add(node.module)
    return found


def test_graph_has_no_top_level_compute_impl_imports() -> None:
    assert _top_level_compute_imports("netlab/core/model/graph.py") == set()


def test_common_modules_do_not_import_compute() -> None:
    for mod in ("clock", "fields", "profiling"):
        assert _top_level_compute_imports(f"netlab/core/common/{mod}.py") == set()


def test_graph_rebinds_from_common_identity() -> None:
    # graph 用的是 core.common 的同一批对象（不是 compute 的副本/重实现）
    assert g.SimClock is c.SimClock
    assert g.read_numeric is f.read_numeric
    assert g.resolve_output is f.resolve_output
    assert g.timed is p.timed


def test_compute_old_paths_still_export_same_objects() -> None:
    # 旧导入路径兼容：compute.clock/fields/profiling 仍可导入到同一对象
    from netlab.core.compute import clock as cc
    from netlab.core.compute import fields as cf
    from netlab.core.compute import profiling as cp

    assert cc.SimClock is c.SimClock
    assert cf.read_numeric is f.read_numeric
    assert cp.timed is p.timed


# ---- B3 R3: project / networks / workspace 顶层去 compute.simulation 依赖（静态验收）----
# 说明：不存在「import netlab.* 后 compute.simulation 不在 sys.modules」这种动态断言——
# netlab/__init__ 会 import scene→scene_engines→全量 compute.*，纯子进程也一样。
# 全域动态验收推迟到 R4（scene/scene_engines 收敛）之后 / R5。故这里只用静态 AST 检查。

_R3_MODULES = ("project", "networks", "workspace")
def _module_body_from_imports(path: str) -> list[str]:
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    mods: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module:
            mods.append(node.module)
    return mods


def test_r3_no_top_level_simulation_import() -> None:
    for mod in _R3_MODULES:
        mods = _module_body_from_imports(f"netlab/core/model/{mod}.py")
        assert not any("compute.simulation" in m for m in mods), mod


def test_r3_construction_is_lazy_inside_function() -> None:
    # 运行时构造点必须用函数体内 lazy import（不得在模块顶层）
    builders = {"project": "_new_simulation", "networks": "_new_simulation"}
    for mod, fn in builders.items():
        tree = ast.parse(Path(f"netlab/core/model/{mod}.py").read_text(encoding="utf-8"))
        found = False
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == fn:
                for inner in ast.walk(node):
                    if isinstance(inner, ast.ImportFrom) and inner.module and "compute.simulation" in inner.module:
                        found = True
        assert found, f"{mod}.{fn} 缺少函数内 lazy import compute.simulation"


def test_r3_annotations_use_contracts_simulation_protocol() -> None:
    for mod in _R3_MODULES:
        tree = ast.parse(Path(f"netlab/core/model/{mod}.py").read_text(encoding="utf-8"))
        ok = False
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and node.module.endswith("contracts.simulation"):
                if any((a.name == "SimulationProtocol") for a in node.names):
                    ok = True
        assert ok, mod


def test_contracts_simulation_does_not_import_compute_implementation() -> None:
    mods = _module_body_from_imports("netlab/core/model/contracts/simulation.py")
    assert not any("compute" in m for m in mods)


# ---- B3 R4a: scene / scene_edit / scene_io 顶层去 compute 实现 import（静态验收）----
_R4A_MODULES = ("scene", "scene_edit", "scene_io")
_R4A_FORBIDDEN = ("compute.computes", "compute.methods", "compute.nodal", "compute.params")


def test_r4a_no_top_level_compute_impl_imports() -> None:
    for mod in _R4A_MODULES:
        mods = _module_body_from_imports(f"netlab/core/model/{mod}.py")
        for bad in _R4A_FORBIDDEN:
            assert not any(m.endswith(bad) for m in mods), f"{mod} 顶层仍有 {bad}"


def _function_level_import_modules(path: str) -> set[str]:
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for inner in ast.walk(node):
                if isinstance(inner, ast.ImportFrom) and inner.module and "compute" in inner.module:
                    mods.add(inner.module)
    return mods


# ---- N-10: 模块顶层 compute 依赖的静态约束（Import / ImportFrom、绝对与相对）----
_CORE_LAYER_MODULES = (
    "model.py",
    "compiled_model.py",
    "runtime.py",
    "graph.py",
    "project.py",
    "networks.py",
    "workspace.py",
    "scene.py",
    "scene_edit.py",
    "scene_io.py",
)


def _module_body_imported_modules(path: str) -> set[str]:
    """返回模块顶层 import 的模块名（同时覆盖 ImportFrom/Import 与相对导入）。"""
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    mods: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            if node.module:
                mods.add(node.module)
            else:
                for alias in node.names:
                    mods.add(alias.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                mods.add(alias.name)
    return mods


def test_n10_core_layer_has_no_top_level_compute_imports() -> None:
    for filename in _CORE_LAYER_MODULES:
        mods = _module_body_imported_modules(f"netlab/core/model/{filename}")
        offenders = sorted(m for m in mods if "compute" in m.split("."))
        assert not offenders, f"{filename} 顶层仍有 compute 依赖: {offenders}"


def test_r4a_used_symbols_imported_lazily() -> None:
    # 被使用的 compute 符号必须在函数体内 lazy import（顶层不得有）
    expect = {
        "scene": {"compute.computes", "compute.params", "compute.methods", "compute.nodal"},
        "scene_edit": {"compute.nodal"},
        "scene_io": {"compute.computes", "compute.methods", "compute.nodal"},
    }
    for mod, needed in expect.items():
        got = _function_level_import_modules(f"netlab/core/model/{mod}.py")
        for n in needed:
            assert any(m.endswith(n) for m in got), f"{mod} 缺少函数内 lazy import {n}"


# ---- B3 R4b: scene_engines 顶层去 compute 实现 import + 全域动态验收（solver 不再加载）----
def test_r4b_scene_engines_no_top_level_nodal_import() -> None:
    # 只要求切断会拉 circuit.solver 的 compute.nodal；computes/methods/params 不拉 solver，
    # 保留顶层以维持既有 monkeypatch(netlab.core.model.scene_engines.prepare_compute) 兼容。
    mods = _module_body_from_imports("netlab/core/model/scene_engines.py")
    assert not any(m.endswith("compute.nodal") for m in mods), "scene_engines 顶层仍有 compute.nodal"


def test_r4b_import_scene_does_not_load_circuit_solver() -> None:
    import subprocess
    import sys
    code = (
        "import netlab.core.model.scene, sys;"
        "assert 'netlab.core.compute.circuit.solver' not in sys.modules, "
        "'circuit.solver loaded';print('OK')"
    )
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "OK" in r.stdout
