"""plugin_sandbox 的进程边界测试。"""

from __future__ import annotations

import pytest

from netlab.core.model.plugin_sandbox import (
    SandboxLimits,
    run_python_sandboxed,
    sandbox_diagnostics,
)
from netlab.plugin_api.v1 import PluginContext


def test_sandbox_runs_python_and_captures_output() -> None:
    result = run_python_sandboxed(
        "print('sandbox-ok')",
        limits=SandboxLimits(timeout_s=10.0),
    )
    assert result.ok
    assert result.exit_code == 0
    assert "sandbox-ok" in result.stdout
    assert result.backend in {"windows-job", "posix-rlimit", "subprocess"}


def test_sandbox_times_out_and_terminates_process() -> None:
    result = run_python_sandboxed(
        "while True:\n    pass",
        limits=SandboxLimits(timeout_s=0.3),
    )
    assert not result.ok
    assert result.timed_out


def test_sandbox_reports_platform_backend() -> None:
    diagnostics = sandbox_diagnostics()
    assert diagnostics["backend"] in {"windows-job", "posix-rlimit", "subprocess"}
    assert "timeout" in diagnostics["limits"]
    assert diagnostics["python"]


def test_plugin_context_exposes_sandbox(tmp_path) -> None:
    context = PluginContext("test.sandbox", tmp_path, tmp_path / "data")
    result = context.run_sandboxed("print('ctx-sandbox-ok')", timeout_s=10.0)
    assert result.ok
    assert "ctx-sandbox-ok" in result.stdout


def test_sandbox_accepts_future_import_at_source_start(tmp_path) -> None:
    context = PluginContext("test.sandbox.future", tmp_path, tmp_path / "data")
    result = context.run_sandboxed(
        "from __future__ import annotations\nprint('future-ok')",
        timeout_s=10.0,
    )
    assert result.ok
    assert "future-ok" in result.stdout


def test_sandbox_limits_validate_values() -> None:
    with pytest.raises(ValueError):
        SandboxLimits(timeout_s=0.0)
    with pytest.raises(ValueError):
        SandboxLimits(memory_mb=8)
    with pytest.raises(ValueError):
        SandboxLimits(max_processes=0)
