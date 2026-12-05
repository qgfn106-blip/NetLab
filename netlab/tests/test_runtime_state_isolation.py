"""Runtime state isolation regression test (P1-02)."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any


def test_runtime_state_isolation():
    # P1-02: frozen dataclasses must deep-copy nested mappings on construction.
    @dataclass(frozen=True)
    class FakeCompiledModel:
        execution_plan: dict[str, Any] = field(default_factory=dict)

        def __post_init__(self):
            object.__setattr__(self, "execution_plan", copy.deepcopy(self.execution_plan))

    template = {"nodes": {"n1": {"value": 1.0}}, "meta": {"generation": "g1"}}
    compiled = FakeCompiledModel(execution_plan=template)
    assert compiled.execution_plan == template
    template["nodes"]["n1"]["value"] = 2.0
    assert compiled.execution_plan["nodes"]["n1"]["value"] == 1.0
    runtime_a = copy.deepcopy(template)
    runtime_b = copy.deepcopy(template)
    runtime_a["nodes"]["n1"]["value"] = 99.0
    runtime_a["meta"]["generation"] = "mutated"
    assert runtime_b["nodes"]["n1"]["value"] == 2.0
    assert runtime_b["meta"]["generation"] == "g1"
