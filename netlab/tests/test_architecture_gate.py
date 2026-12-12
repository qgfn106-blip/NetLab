"""架构门禁 A8 负向测试：必须能拦截未登记的动态导入。"""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _checker():
    spec = importlib.util.spec_from_file_location("netlab_check_architecture", ROOT / "tools" / "check_architecture.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _mods(code: str):
    return {"netlab.evil": {"tree": ast.parse(code)}}


def test_a8_blocks_unlisted_importlib_import_module() -> None:
    checker = _checker()
    violations = checker.check_a8_dynamic_imports(
        _mods("import importlib\nimportlib.import_module('netlab.core.runtime.runtime')\n")
    )
    assert violations == [{"module": "netlab.evil", "target": "netlab.core.runtime.runtime", "line": "2"}]


def test_a8_blocks_unlisted_dunder_import() -> None:
    checker = _checker()
    violations = checker.check_a8_dynamic_imports(_mods("__import__('netlab.server')\n"))
    assert len(violations) == 1
    assert violations[0]["target"] == "netlab.server"


def test_a8_allows_registered_assembly_seam() -> None:
    checker = _checker()
    violations = checker.check_a8_dynamic_imports(
        {"netlab.core.compute.assembly": {"tree": ast.parse("import importlib\nimportlib.import_module('..model.engine_registry', __package__)\n")}}
    )
    assert violations == []


def test_a3_blocks_module_level_container_singleton() -> None:
    checker = _checker()
    violations = checker.check_a3(
        _mods("from netlab.bootstrap.container import AppContainer\n_CONTAINER = AppContainer()\n"),
        {"mutable_globals_whitelist": []},
    )
    assert violations == [{"module": "netlab.evil", "name": "_CONTAINER", "line": "2"}]
