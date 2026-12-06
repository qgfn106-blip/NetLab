"""应用服务集合。"""
from __future__ import annotations

from typing import Any

from .analysis import AnalysisService
from .network import NetworkService
from .project import ProjectService
from .plugin import PluginService
from .results import ResultExportService
from .simulation import SimulationService


class ApplicationServices:
    """统一应用服务门面：三种界面共享同一用例入口。"""

    def __init__(
        self,
        network: NetworkService | None = None,
        *,
        plugin_manager: Any = None,
        plugin_center: Any = None,
    ) -> None:
        self.project = ProjectService()
        self.simulation = SimulationService()
        self.plugin = PluginService(plugin_manager)
        self.plugin_center = plugin_center
        self.analysis = AnalysisService()
        self.results = ResultExportService()
        self.network = network or NetworkService()

    def bind_network(self, network: Any) -> "ApplicationServices":
        """绑定当前应用容器的网络服务；供组装根/HTTP 工厂使用。"""
        self.network.bind(network)
        return self

    # 任务书中的显式用例名（保持 PascalCase 以对应架构清单）
    def CreateProject(self, *args, **kwargs):
        return self.project.create(*args, **kwargs)

    def LoadProject(self, *args, **kwargs):
        return self.project.load(*args, **kwargs)

    def SaveProject(self, *args, **kwargs):
        return self.project.save(*args, **kwargs)

    def CompileModel(self, *args, **kwargs):
        from ...core.compiler.compiler import ModelCompiler

        return ModelCompiler().compile(*args, **kwargs)

    def CreateSimulation(self, *args, **kwargs):
        return self.simulation.create(*args, **kwargs)

    def StepSimulation(self, *args, **kwargs):
        return self.simulation.step(*args, **kwargs)

    def PauseSimulation(self, *args, **kwargs):
        return self.simulation.pause(*args, **kwargs)

    def ResetSimulation(self, *args, **kwargs):
        return self.simulation.reset(*args, **kwargs)

    def SaveRuntimeSnapshot(self, *args, **kwargs):
        return self.simulation.save_snapshot(*args, **kwargs)

    def RestoreRuntimeSnapshot(self, *args, **kwargs):
        return self.simulation.restore_snapshot(*args, **kwargs)

    def InstallPlugin(self, *args, **kwargs):
        return self.plugin.install(*args, **kwargs)

    def EnablePlugin(self, *args, **kwargs):
        return self.plugin.enable(*args, **kwargs)

    def DisablePlugin(self, *args, **kwargs):
        return self.plugin.disable(*args, **kwargs)

    def UnloadPlugin(self, *args, **kwargs):
        return self.plugin.unload(*args, **kwargs)

    def RunAnalysis(self, operation, **kwargs):
        return self.analysis.run(operation, **kwargs)

    def ExportResults(self, payload, **kwargs):
        return self.results.export(payload, **kwargs)


__all__ = [
    "ApplicationServices",
    "ProjectService",
    "SimulationService",
    "PluginService",
    "AnalysisService",
    "ResultExportService",
    "NetworkService",
]
