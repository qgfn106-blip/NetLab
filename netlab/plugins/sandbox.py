"""插件资源沙箱兼容入口：实现仍在 core.model.plugin_sandbox，迁移中。"""
from ..core.model.plugin_sandbox import SandboxLimits, SandboxResult, run_python_sandboxed, sandbox_diagnostics

__all__ = ["SandboxLimits", "SandboxResult", "run_python_sandboxed", "sandbox_diagnostics"]
