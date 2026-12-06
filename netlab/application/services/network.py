"""网络应用服务：把 NetworkContainer 包装成应用层可注入的服务。"""

from __future__ import annotations

from typing import Any


class NetworkService:
    """应用服务中的网络子服务。

    这不是第二个网络容器：它只持有当前 NetworkContainer 的引用，并把调用
    转发给容器。包装层的价值是让 HTTP/桌面/CLI 都从 ApplicationServices
    取得网络能力，而不是各自绕过应用层直接摸到模型层对象。
    """

    def __init__(self, network: Any | None = None) -> None:
        self._network = network

    def bind(self, network: Any) -> "NetworkService":
        self._network = network
        return self

    @property
    def network(self) -> Any:
        network = self._network
        if network is None:
            raise RuntimeError("NetworkService 尚未绑定 NetworkContainer")
        return network

    @property
    def lock(self) -> Any:
        return self.network.lock

    @property
    def scene(self) -> Any:
        return self.network.scene

    def info(self, *args: Any, **kwargs: Any) -> Any:
        return self.network.info(*args, **kwargs)

    def load_scene(self, *args: Any, **kwargs: Any) -> Any:
        return self.network.load_scene(*args, **kwargs)

    def mutate(self, *args: Any, **kwargs: Any) -> Any:
        return self.network.mutate(*args, **kwargs)

    def step_once(self, *args: Any, **kwargs: Any) -> Any:
        return self.network.step_once(*args, **kwargs)

    def __getattr__(self, name: str) -> Any:
        # 2026-12 迁移期：旧路由仍直接调用 NetworkContainer 的完整 API。
        # 只对非下划线属性做显式转发，避免把内部字段/拼写错误静默吃掉。
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self.network, name)


__all__ = ["NetworkService"]
