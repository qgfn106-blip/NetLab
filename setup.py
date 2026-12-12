"""setuptools build hook: wheel 必须自带运行所需的前端与内置插件资源。"""
from __future__ import annotations

import shutil
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py as _build_py

ROOT = Path(__file__).resolve().parent


class BuildPy(_build_py):
    def run(self) -> None:
        super().run()
        self._copy_runtime_tree(ROOT / "frontend", Path(self.build_lib) / "netlab" / "static",
                                ignore=("*.ts", "tests", "e2e", "scripts", "tools", "node_modules", "*.map"))
        self._copy_runtime_tree(ROOT / "extensions", Path(self.build_lib) / "netlab" / "_bundled" / "extensions",
                                ignore=("__pycache__", "*.pyc"))
        # R04-19：canonical 契约 schema 属于运行期资源，wheel 必须自带，
        # 且与 contracts.schema_dir() 的包内路径保持一致。
        self._copy_runtime_tree(ROOT / "docs" / "canonical" / "contracts" / "schemas",
                                Path(self.build_lib) / "netlab" / "contracts" / "schemas",
                                ignore=("__pycache__", "*.pyc"))

    @staticmethod
    def _copy_runtime_tree(source: Path, target: Path, *, ignore: tuple[str, ...]) -> None:
        if not source.is_dir():
            raise RuntimeError(f"构建 wheel 缺少运行时资源目录：{source}")
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(
            source,
            target,
            ignore=shutil.ignore_patterns(*ignore),
            dirs_exist_ok=True,
        )


setup(cmdclass={"build_py": BuildPy})
