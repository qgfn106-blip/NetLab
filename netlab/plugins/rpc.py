"""插件 RPC 边界：宿主只暴露白名单能力，不转发任意 Python 对象。"""
from __future__ import annotations

from typing import Any, Callable, Mapping


class PluginRPCError(RuntimeError):
    pass


class PluginRPC:
    """最小 RPC 分发器；第三方插件只能调用已注册的只读/受控能力。"""

    def __init__(self) -> None:
        self._handlers: dict[str, Callable[..., Any]] = {}

    def register(self, name: str, handler: Callable[..., Any]) -> None:
        self._handlers[str(name)] = handler

    def call(self, name: str, **kwargs: Any) -> Any:
        try:
            handler = self._handlers[str(name)]
        except KeyError as exc:
            raise PluginRPCError("未注册的插件能力: " + str(name)) from exc
        return handler(**kwargs)

    def capabilities(self) -> Mapping[str, str]:
        return {name: getattr(handler, "__doc__", "") or "" for name, handler in self._handlers.items()}
