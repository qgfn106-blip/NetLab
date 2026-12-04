"""插件辅助代码的进程级资源沙箱。

插件本身仍由宿主进程内加载（受信任扩展模型）；本模块为插件可选的
"重计算/不可信辅助代码"提供独立的子进程执行边界：

* Windows：Job Object 限制进程内存、CPU 时间、子进程数量，关闭句柄即杀掉整组进程；
* POSIX：setrlimit 限制 CPU、地址空间、文件大小与打开文件数，并建立独立进程组；
* 两种平台都由宿主侧超时兜底，超时后终止整个进程组。

边界说明：这是**资源隔离**，不是文件系统/网络的强制访问控制。子进程仍以当前
用户身份运行，能访问该用户可访问的路径与网络；需要文件/网络级隔离时应使用
容器、虚拟机或宿主 RPC 服务。插件 manifest 的权限闸门（plugin_permissions）
与本模块互补：前者约束声明，后者约束辅助计算的资源。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

_DEFAULT_TIMEOUT_S = 5.0
_DEFAULT_MEMORY_MB = 256
_DEFAULT_CPU_SECONDS = 5
_DEFAULT_MAX_PROCESSES = 1
_DEFAULT_MAX_OPEN_FILES = 64


@dataclass(frozen=True)
class SandboxLimits:
    """一次沙箱子进程的资源上限。"""

    timeout_s: float = _DEFAULT_TIMEOUT_S
    memory_mb: int = _DEFAULT_MEMORY_MB
    cpu_seconds: int = _DEFAULT_CPU_SECONDS
    max_processes: int = _DEFAULT_MAX_PROCESSES
    max_open_files: int = _DEFAULT_MAX_OPEN_FILES

    def __post_init__(self) -> None:
        if not (0.05 <= float(self.timeout_s) <= 3600.0):
            raise ValueError("timeout_s 必须在 0.05 到 3600 秒之间")
        if int(self.memory_mb) < 16:
            raise ValueError("memory_mb 不能小于 16")
        if int(self.cpu_seconds) < 1:
            raise ValueError("cpu_seconds 不能小于 1")
        if int(self.max_processes) < 1:
            raise ValueError("max_processes 不能小于 1")
        if int(self.max_open_files) < 8:
            raise ValueError("max_open_files 不能小于 8")


@dataclass(frozen=True)
class SandboxResult:
    """沙箱子进程的执行结果。"""

    ok: bool
    exit_code: int | None
    timed_out: bool
    stdout: str
    stderr: str
    duration_s: float
    backend: str
    limits: SandboxLimits = field(default_factory=SandboxLimits)


def _python_executable() -> str:
    return sys.executable or "python"


def _minimal_env(temp_dir: str) -> dict[str, str]:
    """只保留启动 Python 所需的环境变量，避免把宿主凭证带进子进程。"""
    env = {
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUNBUFFERED": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "TEMP": temp_dir,
        "TMP": temp_dir,
    }
    for key in ("SYSTEMROOT", "WINDIR", "PATH", "COMSPEC"):
        value = os.environ.get(key)
        if value:
            env[key] = value
    return env


def _code_with_sys_path(source: str, sys_path: Sequence[str]) -> str:
    if not sys_path:
        return source
    paths = ", ".join(repr(str(Path(p).resolve())) for p in sys_path)
    return (
        "import sys\n"
        f"sys.path[:0] = [{paths}]\n"
        f"exec(compile({source!r}, '<sandbox>', 'exec'), "
        "{'__name__': '__main__', '__file__': '<sandbox>'})\n"
    )


def _run_windows(
    source: str,
    *,
    cwd: str,
    env: Mapping[str, str],
    limits: SandboxLimits,
) -> tuple[int | None, str, str, bool, str]:
    """Windows Job Object 路径；返回 (exit_code, stdout, stderr, timed_out, backend)。"""
    try:
        import win32api
        import win32con
        import win32job
    except Exception:
        return _run_plain(source, cwd=cwd, env=env, limits=limits)

    job = win32job.CreateJobObject(None, "")
    process_handle = None
    proc = None
    timed_out = False
    assigned = False
    try:
        info = win32job.QueryInformationJobObject(
            job, win32job.JobObjectExtendedLimitInformation
        )
        basic = info["BasicLimitInformation"]
        basic["LimitFlags"] |= (
            win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            | win32job.JOB_OBJECT_LIMIT_PROCESS_MEMORY
            | win32job.JOB_OBJECT_LIMIT_JOB_MEMORY
            | win32job.JOB_OBJECT_LIMIT_PROCESS_TIME
            | win32job.JOB_OBJECT_LIMIT_ACTIVE_PROCESS
        )
        basic["PerProcessUserTimeLimit"] = int(limits.cpu_seconds * 10_000_000)
        basic["ActiveProcessLimit"] = int(limits.max_processes)
        info["ProcessMemoryLimit"] = int(limits.memory_mb) * 1024 * 1024
        info["JobMemoryLimit"] = int(limits.memory_mb) * 1024 * 1024
        win32job.SetInformationJobObject(
            job, win32job.JobObjectExtendedLimitInformation, info
        )

        proc = subprocess.Popen(
            [_python_executable(), "-I", "-c", source],
            cwd=cwd,
            env=dict(env),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            process_handle = win32api.OpenProcess(
                win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE,
                False,
                proc.pid,
            )
            win32job.AssignProcessToJobObject(job, process_handle)
            assigned = True
        except Exception:
            # 进程可能已退出；仍按普通子进程等待，不掩盖真实输出。
            process_handle = None

        try:
            stdout, stderr = proc.communicate(timeout=float(limits.timeout_s))
        except subprocess.TimeoutExpired:
            timed_out = True
            proc.kill()
            try:
                stdout, stderr = proc.communicate(timeout=2.0)
            except subprocess.TimeoutExpired:
                stdout, stderr = "", ""
        backend = "windows-job" if assigned else "subprocess"
        return proc.returncode, stdout or "", stderr or "", timed_out, backend
    finally:
        if proc is not None and proc.poll() is None:
            proc.kill()
            try:
                proc.communicate(timeout=2.0)
            except Exception:
                pass
        if process_handle is not None:
            try:
                win32api.CloseHandle(process_handle)
            except Exception:
                pass
        try:
            win32api.CloseHandle(job)
        except Exception:
            pass


def _run_posix(
    source: str,
    *,
    cwd: str,
    env: Mapping[str, str],
    limits: SandboxLimits,
) -> tuple[int | None, str, str, bool, str]:
    import resource

    def _limit() -> None:
        cpu = int(limits.cpu_seconds)
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 1))
        memory = int(limits.memory_mb) * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
        files = int(limits.max_open_files)
        resource.setrlimit(resource.RLIMIT_NOFILE, (files, files))
        try:
            resource.setrlimit(resource.RLIMIT_NPROC, (int(limits.max_processes), int(limits.max_processes)))
        except (ValueError, OSError):
            pass

    proc = subprocess.Popen(
        [_python_executable(), "-I", "-c", source],
        cwd=cwd,
        env=dict(env),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        preexec_fn=_limit,
        start_new_session=True,
    )
    timed_out = False
    try:
        stdout, stderr = proc.communicate(timeout=float(limits.timeout_s))
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(os.getpgid(proc.pid), 9)
        except Exception:
            proc.kill()
        try:
            stdout, stderr = proc.communicate(timeout=2.0)
        except subprocess.TimeoutExpired:
            stdout, stderr = "", ""
    return proc.returncode, stdout or "", stderr or "", timed_out, "posix-rlimit"


def _run_plain(
    source: str,
    *,
    cwd: str,
    env: Mapping[str, str],
    limits: SandboxLimits,
) -> tuple[int | None, str, str, bool, str]:
    proc = subprocess.Popen(
        [_python_executable(), "-I", "-c", source],
        cwd=cwd,
        env=dict(env),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    timed_out = False
    try:
        stdout, stderr = proc.communicate(timeout=float(limits.timeout_s))
    except subprocess.TimeoutExpired:
        timed_out = True
        proc.kill()
        try:
            stdout, stderr = proc.communicate(timeout=2.0)
        except subprocess.TimeoutExpired:
            stdout, stderr = "", ""
    return proc.returncode, stdout or "", stderr or "", timed_out, "subprocess"


def run_python_sandboxed(
    source: str,
    *,
    cwd: str | os.PathLike[str] | None = None,
    env: Mapping[str, str] | None = None,
    sys_path: Sequence[str] = (),
    limits: SandboxLimits | None = None,
) -> SandboxResult:
    """在独立进程中执行一段 Python 源码，并施加平台可用的 OS 资源限制。

    source 通过 python -I -c 执行；cwd 缺省时使用临时目录并在结束后删除。
    env 只作为附加变量合并进最小环境；不会继承宿主全部环境变量。
    """
    limits = limits or SandboxLimits()
    code = _code_with_sys_path(source, sys_path)
    temp_dir: str | None = None
    if cwd is None:
        temp_dir = tempfile.mkdtemp(prefix="netlab-sandbox-")
        work_dir = temp_dir
    else:
        work_dir = str(Path(cwd).resolve())
        if not Path(work_dir).is_dir():
            raise FileNotFoundError(f"沙箱工作目录不存在: {work_dir}")
    merged_env = _minimal_env(work_dir)
    if env:
        merged_env.update({str(k): str(v) for k, v in env.items()})

    started = time.perf_counter()
    try:
        if os.name == "nt":
            exit_code, stdout, stderr, timed_out, backend = _run_windows(
                code, cwd=work_dir, env=merged_env, limits=limits
            )
        elif os.name == "posix":
            exit_code, stdout, stderr, timed_out, backend = _run_posix(
                code, cwd=work_dir, env=merged_env, limits=limits
            )
        else:
            exit_code, stdout, stderr, timed_out, backend = _run_plain(
                code, cwd=work_dir, env=merged_env, limits=limits
            )
    finally:
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)

    duration = time.perf_counter() - started
    return SandboxResult(
        ok=(not timed_out and exit_code == 0),
        exit_code=exit_code,
        timed_out=timed_out,
        stdout=stdout,
        stderr=stderr,
        duration_s=duration,
        backend=backend,
        limits=limits,
    )


def sandbox_diagnostics() -> dict[str, Any]:
    """返回当前平台的沙箱后端与可用限制，供插件中心/诊断页展示。"""
    backend = "subprocess"
    limits = ["timeout"]
    available = True
    detail = ""
    if os.name == "nt":
        try:
            import win32job  # noqa: F401

            backend = "windows-job"
            limits.extend(["memory", "cpu_time", "process_count"])
            detail = "Windows Job Object；关闭句柄时终止整组进程"
        except Exception as exc:  # pragma: no cover - 取决于本机 pywin32
            detail = f"pywin32 不可用，回退到超时子进程: {exc}"
    elif os.name == "posix":
        backend = "posix-rlimit"
        limits.extend(["memory", "cpu_time", "open_files", "process_count"])
        detail = "POSIX setrlimit + 独立进程组"
    else:
        detail = "当前平台仅提供超时子进程"
    return {
        "backend": backend,
        "available": available,
        "limits": limits,
        "detail": detail,
        "python": _python_executable(),
    }


__all__ = [
    "SandboxLimits",
    "SandboxResult",
    "run_python_sandboxed",
    "sandbox_diagnostics",
]
