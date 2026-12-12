"""兼容再导出：请求作用域解析位于 netlab.interfaces.service_scope。

放在中性模块里，避免 netlab.server_* 通过 interfaces.http 包导入时触发与 .app
的循环依赖。新代码请直接从 netlab.interfaces.service_scope 导入。
"""

from __future__ import annotations

from ..service_scope import (
    ScopedFem,
    ScopedService,
    ScopedWorkspace,
    bind_container,
    current_container,
    reset_container,
)

__all__ = [
    "ScopedFem",
    "ScopedService",
    "ScopedWorkspace",
    "bind_container",
    "current_container",
    "reset_container",
]
