"""plugin_sandbox 的进程边界测试。"""

from __future__ import annotations

import subprocess
import sys
import types

import pytest

import netlab.core.model.plugin_sandbox as plugin_sandbox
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


def test_sandbox_limits_validate_cpu_and_open_files() -> None:
    with pytest.raises(ValueError):
        SandboxLimits(cpu_seconds=0)
    with pytest.raises(ValueError):
        SandboxLimits(max_open_files=4)


def test_plain_backend_runs_and_times_out(tmp_path) -> None:
    env = {
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUNBUFFERED": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "TEMP": str(tmp_path),
        "TMP": str(tmp_path),
    }
    code, stdout, _stderr, timed_out, backend = plugin_sandbox._run_plain(
        "print('plain-ok')",
        cwd=str(tmp_path),
        env=env,
        limits=SandboxLimits(timeout_s=10.0),
    )
    assert code == 0
    assert "plain-ok" in stdout
    assert not timed_out
    assert backend == "subprocess"
    _code, _stdout, _stderr, timed_out2, _backend = plugin_sandbox._run_plain(
        "while True:\n    pass",
        cwd=str(tmp_path),
        env=env,
        limits=SandboxLimits(timeout_s=0.2),
    )
    assert timed_out2


def test_sandbox_rejects_missing_working_directory(tmp_path) -> None:
    with pytest.raises(FileNotFoundError):
        run_python_sandboxed("print(1)", cwd=tmp_path / "missing")


def test_sandbox_merges_extra_environment() -> None:
    result = run_python_sandboxed(
        "import os; print(os.environ['NETLAB_SANDBOX_TEST'])",
        env={"NETLAB_SANDBOX_TEST": "env-ok"},
        limits=SandboxLimits(timeout_s=10.0),
    )
    assert result.ok
    assert "env-ok" in result.stdout


def test_sandbox_diagnostics_posix_and_unknown(monkeypatch) -> None:
    monkeypatch.setattr(plugin_sandbox.os, "name", "posix")
    assert plugin_sandbox.sandbox_diagnostics()["backend"] == "posix-rlimit"
    monkeypatch.setattr(plugin_sandbox.os, "name", "java")
    assert plugin_sandbox.sandbox_diagnostics()["backend"] == "subprocess"


class _FakeProcess:
    def __init__(self, *, timeout_twice: bool = False, linger: bool = False) -> None:
        self.pid = 4321
        self.returncode = 0
        self.timeout_twice = timeout_twice
        self.linger = linger
        self.communicate_calls = 0
        self.killed = False

    def communicate(self, timeout=None):
        self.communicate_calls += 1
        if self.timeout_twice and self.communicate_calls <= 2:
            raise subprocess.TimeoutExpired(cmd="python", timeout=timeout)
        if self.linger and self.communicate_calls >= 2:
            raise RuntimeError("communicate failed after kill")
        return ("fake-stdout", "")

    def kill(self) -> None:
        self.killed = True
        self.returncode = -9

    def poll(self):
        if self.linger and not self.killed:
            return None
        return self.returncode


def _fake_windows_modules(*, open_process_error: bool = False, close_error: bool = False):
    job = object()
    state = {"job": job, "info": None}

    def create_job(_attrs, _name):
        return job

    def query_info(_job, _flag):
        return {"BasicLimitInformation": {"LimitFlags": 0}}

    def set_info(_job, _flag, info):
        state["info"] = info

    def open_process(*_args):
        if open_process_error:
            raise OSError("OpenProcess denied")
        return object()

    def close_handle(*_args):
        if close_error:
            raise OSError("CloseHandle failed")

    win32job = types.SimpleNamespace(
        CreateJobObject=create_job,
        AssignProcessToJobObject=lambda *_args: None,
        QueryInformationJobObject=query_info,
        SetInformationJobObject=set_info,
        JobObjectExtendedLimitInformation=1,
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE=1,
        JOB_OBJECT_LIMIT_PROCESS_MEMORY=2,
        JOB_OBJECT_LIMIT_JOB_MEMORY=4,
        JOB_OBJECT_LIMIT_PROCESS_TIME=8,
        JOB_OBJECT_LIMIT_ACTIVE_PROCESS=16,
    )
    win32api = types.SimpleNamespace(OpenProcess=open_process, CloseHandle=close_handle)
    win32con = types.SimpleNamespace(PROCESS_SET_QUOTA=1, PROCESS_TERMINATE=2)
    return win32api, win32con, win32job, state


def _use_fake_windows(monkeypatch, *, open_process_error: bool = False, close_error: bool = False):
    win32api, win32con, win32job, state = _fake_windows_modules(
        open_process_error=open_process_error, close_error=close_error
    )
    for name, module in (("win32api", win32api), ("win32con", win32con), ("win32job", win32job)):
        monkeypatch.setitem(sys.modules, name, module)
    return state


def _plain_env(tmp_path) -> dict[str, str]:
    return {
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUNBUFFERED": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "TEMP": str(tmp_path),
        "TMP": str(tmp_path),
    }


def test_windows_backend_applies_job_limits(monkeypatch, tmp_path) -> None:
    state = _use_fake_windows(monkeypatch)
    monkeypatch.setattr(plugin_sandbox.subprocess, "Popen", lambda *args, **kwargs: _FakeProcess())
    result = plugin_sandbox._run_windows(
        "print('fake')",
        cwd=str(tmp_path),
        env=_plain_env(tmp_path),
        limits=SandboxLimits(memory_mb=64, cpu_seconds=2, max_processes=1),
    )
    assert result == (0, "fake-stdout", "", False, "windows-job")
    assert state["info"]["ProcessMemoryLimit"] == 64 * 1024 * 1024
    assert state["info"]["JobMemoryLimit"] == 64 * 1024 * 1024


def test_windows_backend_falls_back_when_job_assignment_fails(monkeypatch, tmp_path) -> None:
    _use_fake_windows(monkeypatch, open_process_error=True)
    monkeypatch.setattr(plugin_sandbox.subprocess, "Popen", lambda *args, **kwargs: _FakeProcess())
    result = plugin_sandbox._run_windows(
        "print('fallback')",
        cwd=str(tmp_path),
        env=_plain_env(tmp_path),
        limits=SandboxLimits(),
    )
    assert result[4] == "subprocess"
    assert result[1] == "fake-stdout"


def test_windows_backend_timeout_and_close_errors(monkeypatch, tmp_path) -> None:
    _use_fake_windows(monkeypatch, close_error=True)
    monkeypatch.setattr(
        plugin_sandbox.subprocess,
        "Popen",
        lambda *args, **kwargs: _FakeProcess(timeout_twice=True),
    )
    result = plugin_sandbox._run_windows(
        "while True: pass",
        cwd=str(tmp_path),
        env=_plain_env(tmp_path),
        limits=SandboxLimits(timeout_s=0.1),
    )
    assert result[3] is True
    assert result[4] == "windows-job"


def test_windows_backend_kills_lingering_process(monkeypatch, tmp_path) -> None:
    _use_fake_windows(monkeypatch)
    proc = _FakeProcess(linger=True)
    monkeypatch.setattr(plugin_sandbox.subprocess, "Popen", lambda *args, **kwargs: proc)
    result = plugin_sandbox._run_windows(
        "print('linger')",
        cwd=str(tmp_path),
        env=_plain_env(tmp_path),
        limits=SandboxLimits(),
    )
    assert proc.killed
    assert result[4] == "windows-job"


def test_windows_backend_falls_back_when_win32_missing(monkeypatch, tmp_path) -> None:
    for name in ("win32api", "win32con", "win32job"):
        monkeypatch.setitem(sys.modules, name, None)
    result = plugin_sandbox._run_windows(
        "print('win-fallback')",
        cwd=str(tmp_path),
        env=_plain_env(tmp_path),
        limits=SandboxLimits(timeout_s=10.0),
    )
    assert result[4] == "subprocess"
    assert "win-fallback" in result[1]


def test_posix_backend_applies_rlimits_and_times_out(monkeypatch, tmp_path) -> None:
    calls: list[tuple[int, tuple[int, int]]] = []

    def setrlimit(which, value):
        calls.append((which, value))

    fake_resource = types.SimpleNamespace(
        RLIMIT_CPU=1,
        RLIMIT_AS=2,
        RLIMIT_NOFILE=3,
        RLIMIT_NPROC=4,
        setrlimit=setrlimit,
    )
    monkeypatch.setitem(sys.modules, "resource", fake_resource)

    class _PosixProcess(_FakeProcess):
        def __init__(self, *args, **kwargs):
            super().__init__(timeout_twice=True)
            callback = kwargs.get("preexec_fn")
            if callback is not None:
                callback()

    monkeypatch.setattr(plugin_sandbox.subprocess, "Popen", _PosixProcess)
    result = plugin_sandbox._run_posix(
        "print('posix')",
        cwd=str(tmp_path),
        env=_plain_env(tmp_path),
        limits=SandboxLimits(cpu_seconds=2, memory_mb=64, max_open_files=32, max_processes=1),
    )
    assert result[3] is True
    assert result[4] == "posix-rlimit"
    assert {which for which, _value in calls} == {1, 2, 3, 4}


def test_plain_backend_handles_second_timeout(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(
        plugin_sandbox.subprocess,
        "Popen",
        lambda *args, **kwargs: _FakeProcess(timeout_twice=True),
    )
    result = plugin_sandbox._run_plain(
        "while True: pass",
        cwd=str(tmp_path),
        env=_plain_env(tmp_path),
        limits=SandboxLimits(timeout_s=0.1),
    )
    assert result[3] is True
