"""请求作用域解析（无应用依赖）：让路由模块在不持有具体容器时定位当前应用。

本模块位于 interfaces 包内，但不导入 interfaces.http 或任何 server 模块，因此可被
server_project、server_blocks、server_analysis 直接依赖，而不会形成循环导入。
"""

from __future__ import annotations

from contextvars import ContextVar, Token
from typing import Any, Callable


_current_container: ContextVar[Any | None] = ContextVar(
    "netlab_http_current_container", default=None
)


def bind_container(container: Any) -> Token:
    return _current_container.set(container)


def reset_container(token: Token) -> None:
    _current_container.reset(token)


def current_container() -> Any | None:
    return _current_container.get()


class ScopedService:
    """按请求解析当前容器的 ApplicationServices；无请求时回退到默认实例。"""

    def __init__(self, default: Any | None = None) -> None:
        self._default = default

    def bind_default(self, service: Any) -> "ScopedService":
        self._default = service
        return self

    def resolve(self) -> Any:
        container = _current_container.get()
        if container is not None:
            services = getattr(container, "services", container)
            network = getattr(services, "network", None)
            return network if network is not None else services
        if self._default is None:
            raise RuntimeError("HTTP 服务尚未绑定应用容器")
        return self._default

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self.resolve(), name)


class ScopedFem:
    """按请求解析当前容器的 FEM；无请求时回退到默认实例。"""

    def __init__(self, default: Any | None = None) -> None:
        self._default = default

    def bind_default(self, fem: Any) -> "ScopedFem":
        self._default = fem
        return self

    def resolve(self) -> Any:
        container = _current_container.get()
        if container is not None:
            return getattr(container, "fem", container)
        if self._default is None:
            raise RuntimeError("HTTP FEM 尚未绑定应用容器")
        return self._default

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self.resolve(), name)


class ScopedWorkspace:
    """可调用对象：返回当前容器的工作区；无请求时回退到默认 getter。"""

    def __init__(self, default: Callable[[], Any] | None = None) -> None:
        self._default = default

    def bind_default(self, getter: Callable[[], Any]) -> "ScopedWorkspace":
        self._default = getter
        return self

    def __call__(self) -> Any:
        container = _current_container.get()
        if container is not None:
            return getattr(container, "workspace", None)
        if self._default is None:
            return None
        return self._default()


__all__ = [
    "ScopedFem",
    "ScopedService",
    "ScopedWorkspace",
    "bind_container",
    "current_container",
    "reset_container",
]
