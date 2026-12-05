"""工程用例：加载/保存/校验，严格与 Runtime 快照分离。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ...core.model.project import load_project, save_project, validate_project


class ProjectService:
    def create(self, name: str = "未命名工程") -> dict[str, Any]:
        return {"version": 8, "name": name, "networks": [], "ui": {}, "blocks": [], "extensions": []}

    def load(self, path: str | Path) -> dict[str, Any]:
        return load_project(str(path))

    def save(self, project: dict[str, Any], path: str | Path) -> Path:
        return save_project(project, str(path))

    def validate(self, project: dict[str, Any]) -> dict[str, Any]:
        return validate_project(project)
