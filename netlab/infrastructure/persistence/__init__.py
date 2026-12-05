"""持久化适配：工程文件与 Runtime 快照严格分离。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ...core.model.project import load_project, save_project, validate_project
from ...core.runtime.runtime import RuntimeSnapshot


class ProjectRepository:
    def load(self, path: str | Path) -> dict[str, Any]:
        return load_project(str(path))

    def save(self, project: dict[str, Any], path: str | Path) -> Path:
        return save_project(project, str(path))

    def validate(self, project: dict[str, Any]) -> dict[str, Any]:
        return validate_project(project)


class SnapshotRepository:
    def save(self, snapshot: RuntimeSnapshot, path: str | Path) -> Path:
        return snapshot.save(path)

    def load(self, path: str | Path) -> RuntimeSnapshot:
        return RuntimeSnapshot.load(path)
