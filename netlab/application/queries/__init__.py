"""应用查询：只读视图，不修改运行态。"""
from __future__ import annotations

from typing import Any

from .dto import ProjectDTO, RuntimeStatusDTO


class ProjectQueries:
    def __init__(self, services: Any) -> None:
        self._services = services

    def summary(self, project: Any) -> ProjectDTO:
        payload = project.to_payload() if hasattr(project, "to_payload") else dict(project)
        networks = tuple(str(item.get("id", item)) if isinstance(item, dict) else str(item) for item in payload.get("networks", ()))
        return ProjectDTO(name=str(payload.get("name", "")), version=int(payload.get("version", 8) or 8), networks=networks)


class RuntimeQueries:
    def __init__(self, services: Any) -> None:
        self._services = services

    def status(self, runtime_id: str = "default") -> RuntimeStatusDTO:
        runtime = self._services.simulation.get(runtime_id)
        return RuntimeStatusDTO(runtime_id=runtime_id, mode=str(getattr(runtime.compiled, "mode", "")), time=float(getattr(runtime.state.clock, "time", 0.0)), running=bool(getattr(runtime, "running", False)), generation=int(getattr(runtime, "generation", 0) or 0))