"""进程适配：为不可信插件辅助代码提供独立进程执行边界。"""
from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class ProcessResult:
    returncode: int
    stdout: str
    stderr: str


def run_python(code: str, *, timeout: float = 30.0, cwd: str | None = None) -> ProcessResult:
    completed = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=timeout, cwd=cwd, check=False)
    return ProcessResult(completed.returncode, completed.stdout, completed.stderr)
