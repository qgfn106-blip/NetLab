"""应用服务门面契约测试。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from netlab.application.services import ApplicationServices


def test_facade_exposes_project_and_export_usecases(tmp_path: Path) -> None:
    services = ApplicationServices()
    project = services.CreateProject("demo")
    assert project["version"] == 8
    assert project["name"] == "demo"
    result = services.ExportResults(
        [{"name": "a", "value": 1}], directory=tmp_path, name="results"
    )
    assert result["format"] == "json"
    assert json.loads(Path(result["path"]).read_text(encoding="utf-8")) == [
        {"name": "a", "value": 1}
    ]


def test_facade_rejects_unknown_analysis_operation() -> None:
    with pytest.raises(ValueError):
        ApplicationServices().RunAnalysis("not-an-operation")


def test_facade_compiles_and_runs_simulation_through_runtime() -> None:
    from netlab.core.model.model import Model
    from netlab.core.model.templates import build_template

    services = ApplicationServices()
    compiled = services.CompileModel(Model.from_payload(build_template("rc_step")))
    runtime_id = services.CreateSimulation(compiled)
    services.StepSimulation(runtime_id, 1e-3)
    runtime = services.simulation.runtime(runtime_id)
    assert runtime.time > 0
    services.PauseSimulation(runtime_id)
    assert runtime.paused is True
    assert runtime.step(1e-3)["paused"] is True
    services.ResetSimulation(runtime_id)
    assert runtime.generation == 0
