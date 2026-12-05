"""A03: RuntimeState 只承载运行态，不复制/导出编辑器表现层字段。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from netlab.core.runtime.runtime import Runtime
from netlab.core.runtime.state import RuntimeState


def _payload() -> dict:
    return {
        "mode": "circuit",
        "integration": "trapezoidal",
        "nodes": [
            {
                "id": "n1",
                "name": "R1",
                "kind": "resistor",
                "params": {"r": 100.0},
                "data": {"value": 1.0},
                "state": {"x": 2.0},
                "position": {"x": 10.0, "y": 20.0},
                "size": {"w": 60.0, "h": 30.0},
                "appearance": {"color": "red"},
            }
        ],
        "edges": [
            {
                "id": "e1",
                "name": "wire",
                "source": "n1",
                "target": "n2",
                "kind": "wire",
                "params": {},
                "state": {"i": 0.1},
                "route": [{"x": 1.0, "y": 2.0}],
                "waypoints": [{"x": 3.0, "y": 4.0}],
                "anchors": {"start": "a"},
                "layout": {"offset": 5.0},
                "appearance": {"dashed": True},
            }
        ],
    }


def test_from_payload_drops_ui_fields_and_deep_copies_runtime_data():
    payload = _payload()
    state = RuntimeState.from_payload(payload)

    node = state.nodes["n1"]
    edge = state.edges["e1"]
    for field in ("position", "size", "appearance"):
        assert not hasattr(node, field)
    for field in ("route", "waypoints", "anchors", "layout", "appearance"):
        assert not hasattr(edge, field)
    assert node.params == {"r": 100.0}
    assert node.state == {"x": 2.0}
    assert edge.state == {"i": 0.1}

    payload["nodes"][0]["params"]["r"] = 999.0
    payload["edges"][0]["state"]["i"] = 9.9
    assert node.params["r"] == 100.0
    assert edge.state["i"] == 0.1


def test_to_payload_exports_only_runtime_fields_and_rejects_legacy_arg():
    state = RuntimeState.from_payload(_payload())
    exported = state.to_payload(include_state=True)
    node = exported["nodes"][0]
    edge = exported["edges"][0]
    for field in ("position", "size", "appearance"):
        assert field not in node
    for field in ("route", "waypoints", "anchors", "layout", "appearance"):
        assert field not in edge
    assert node["state"] == {"x": 2.0}
    assert edge["state"] == {"i": 0.1}
    with pytest.raises(TypeError):
        state.to_payload(authored_data={})


def test_runtime_state_mutation_does_not_change_compiled_payload():
    payload = _payload()

    class FakeCompiled:
        mode = "circuit"
        model_fingerprint = "model-f"
        fingerprint = "compiled-f"
        nodes = ()

        def execution_payload(self):
            return payload

    class FakeBackend:
        def dispose(self):
            pass

    runtime = Runtime(FakeCompiled(), backend=FakeBackend())
    runtime.scene.nodes["n1"].params["r"] = 42.0
    runtime.scene.edges["e1"].state["i"] = 5.0
    assert payload["nodes"][0]["params"]["r"] == 100.0
    assert payload["edges"][0]["state"]["i"] == 0.1
