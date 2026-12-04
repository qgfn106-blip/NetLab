"""运行态快照 HTTP 入口：导出、步进后恢复、格式校验。"""

from __future__ import annotations

from netlab.core.model.runtime import SNAPSHOT_FILE_FORMAT, SNAPSHOT_VERSION


def test_runtime_snapshot_roundtrip(client) -> None:
    first = client.get("/api/runtime/snapshot")
    assert first.status_code == 200
    body = first.json()
    assert body["format"] == SNAPSHOT_FILE_FORMAT
    snapshot = body["snapshot"]
    assert snapshot["version"] == SNAPSHOT_VERSION
    clock0 = snapshot["state"]["clock"]

    stepped = client.post("/api/control", json={"action": "step", "steps": 1})
    assert stepped.status_code == 200
    moved = client.get("/api/runtime/snapshot").json()["snapshot"]["state"]["clock"]
    assert moved > clock0

    restored = client.post(
        "/api/runtime/snapshot/restore",
        json={"format": body["format"], "snapshot": snapshot},
    )
    assert restored.status_code == 200
    assert restored.json()["runtime"]["time"] == clock0
    after = client.get("/api/runtime/snapshot").json()["snapshot"]["state"]["clock"]
    assert after == clock0


def test_runtime_snapshot_restore_rejects_unknown_format(client) -> None:
    body = client.get("/api/runtime/snapshot").json()
    response = client.post(
        "/api/runtime/snapshot/restore",
        json={"format": "not-a-runtime-snapshot", "snapshot": body["snapshot"]},
    )
    assert response.status_code == 422
    assert "运行态快照" in response.json()["detail"]
