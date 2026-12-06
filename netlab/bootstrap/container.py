"""应用容器：每个 HTTP/桌面应用实例拥有独立的组装根。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..application.services import ApplicationServices
from ..core.compute.fem import FemSimulation
from ..core.compute.simulation import default_simulation
from ..core.model.engine_registry import EngineRegistry
from ..core.model.networks import NetworkContainer
from ..plugin_center.service import PluginCenterService
from ..plugins.manager import PLUGIN_DATA_ROOT, PluginManager
from ..plugins.security import PluginSecurityPolicy, PluginTrustStore


class AppContainer:
    """一次进程内应用的完整对象图。

    AppContainer 只负责创建并持有对象；它不注册 FastAPI 路由、不读写
    模块级 SERVICE。因此同一进程里可以安全地创建多个容器（测试、桌面
    多窗口、嵌入式宿主），每个容器的网络、FEM、应用服务和工程状态互不影响。
    """

    def __init__(self) -> None:
        self.engine_registry = EngineRegistry()
        self.network = NetworkContainer(
            default_simulation(engine_registry=self.engine_registry),
            name="网络 1",
            engine_registry=self.engine_registry,
        )
        self.fem = FemSimulation()
        # 插件目录是共享的静态 Catalog；这里创建的是本应用独占的可变执行上下文。
        # 生产容器拒绝未验证插件，第三方插件须在插件中心显式授权（trusted）。
        security_policy = PluginSecurityPolicy(
            allow_unverified=False,
            trust_store=PluginTrustStore(PLUGIN_DATA_ROOT / "trust.json"),
        )
        self.plugin_manager = PluginManager(
            engine_registry=self.engine_registry,
            security_policy=security_policy,
        )
        self.plugin_center = PluginCenterService(manager=self.plugin_manager)
        self.services = ApplicationServices(
            plugin_manager=self.plugin_manager,
            plugin_center=self.plugin_center,
        )
        self.services.bind_network(self.network)

        # 与旧 server 模块的进程级状态同名，但这里属于实例，不做全局变量。
        self.workspace: Path | None = None
        self.last_project: dict[str, Any] | None = None
        self.last_project_library: str | None = None
        self._disposed = False

    def set_workspace(self, root: Path | str | None) -> None:
        self.workspace = Path(root) if root is not None else None

    def dispose(self) -> None:
        """释放容器持有的线程/仿真资源；可重复调用。"""
        if self._disposed:
            return
        self._disposed = True
        errors: list[BaseException] = []
        for resource in (self.network, self.fem):
            try:
                resource.shutdown()
            except BaseException as exc:  # pragma: no cover - 清理阶段尽力而为
                errors.append(exc)
        if errors:
            raise errors[0]

    close = dispose

    def __enter__(self) -> "AppContainer":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.dispose()


__all__ = ["AppContainer"]
