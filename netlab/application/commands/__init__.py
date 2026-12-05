"""应用命令：HTTP/桌面/CLI 共用同一组用例命令。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CreateProjectCommand:
    name: str
    path: str | None = None


@dataclass(frozen=True)
class LoadProjectCommand:
    path: str


@dataclass(frozen=True)
class SaveProjectCommand:
    project: Any
    path: str


@dataclass(frozen=True)
class CompileModelCommand:
    model: Any


@dataclass(frozen=True)
class CreateSimulationCommand:
    compiled: Any
    runtime_id: str = "default"


@dataclass(frozen=True)
class StepSimulationCommand:
    runtime_id: str = "default"
    dt: float | None = None


@dataclass(frozen=True)
class PluginCommand:
    action: str
    plugin_id: str


class CommandBus:
    """显式命令分发；不把 FastAPI 请求对象传入应用层。"""

    def __init__(self, services: Any) -> None:
        self._services = services

    def dispatch(self, command: Any) -> Any:
        s = self._services
        if isinstance(command, CreateProjectCommand):
            return s.CreateProject(command.name, path=command.path)
        if isinstance(command, LoadProjectCommand):
            return s.LoadProject(command.path)
        if isinstance(command, SaveProjectCommand):
            return s.SaveProject(command.project, command.path)
        if isinstance(command, CompileModelCommand):
            return s.CompileModel(command.model)
        if isinstance(command, CreateSimulationCommand):
            return s.CreateSimulation(command.compiled, runtime_id=command.runtime_id)
        if isinstance(command, StepSimulationCommand):
            return s.StepSimulation(command.runtime_id, dt=command.dt)
        if isinstance(command, PluginCommand):
            return getattr(s, {"install": "InstallPlugin", "enable": "EnablePlugin", "disable": "DisablePlugin", "unload": "UnloadPlugin"}[command.action])(command.plugin_id)
        raise TypeError(f"未知应用命令: {type(command).__name__}")