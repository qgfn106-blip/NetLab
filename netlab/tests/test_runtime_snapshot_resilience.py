"""A13：Runtime Snapshot 损坏、版本、指纹与跨运行时恢复测试。"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from netlab.core.common.limits import ValidationError
from netlab.core.model import Model
from netlab.core.model.templates import build_template
from netlab.core.runtime.runtime import Runtime, RuntimeSnapshot


def _compiled():
    return Model.from_payload(build_template("rc_step")).compile()


def _runtime() -> Runtime:
    runtime = Runtime(_compiled())
    runtime.initialize()
    runtime.step(1.0e-4)
    return runtime


def test_snapshot_save_load_cross_runtime(tmp_path: Path) -> None:
    source = _runtime()
    source.step(1.0e-4)
    target = tmp_path / "nested" / "snapshot.json"
    source.save_snapshot(target)

    restored = Runtime(_compiled())
    restored.restore_from_file(target)
    assert restored.time == pytest.approx(source.time)
    assert restored.snapshot().to_payload()["state"] == source.snapshot().to_payload()["state"]


def test_snapshot_rejects_truncated_json(tmp_path: Path) -> None:
    path = tmp_path / "broken.json"
    path.write_text('{"format": "netlab-runtime-snapshot-file/1", "snapshot": ', encoding="utf-8")
    with pytest.raises(ValidationError, match="不是合法 JSON"):
        RuntimeSnapshot.load(path)


def test_snapshot_rejects_missing_checksum() -> None:
    payload = _runtime().snapshot().to_payload()
    payload.pop("checksum")
    with pytest.raises(ValidationError, match="缺少校验和"):
        RuntimeSnapshot.from_payload(payload)


def test_snapshot_rejects_tampered_state() -> None:
    runtime = _runtime()
    payload = runtime.snapshot().to_payload()
    payload["state"]["clock"] = 999.0
    tampered = RuntimeSnapshot.from_payload(payload)
    with pytest.raises(ValidationError, match="校验和无效"):
        runtime.restore(tampered)


def test_snapshot_rejects_incompatible_version() -> None:
    runtime = _runtime()
    snapshot = runtime.snapshot()
    payload = snapshot.to_payload()
    payload["version"] = "runtime-snapshot/999"
    broken = RuntimeSnapshot.from_payload(payload)
    with pytest.raises(ValidationError, match="版本不兼容"):
        runtime.restore(broken)


def test_snapshot_rejects_model_and_compiled_fingerprint_mismatch() -> None:
    runtime = _runtime()
    snapshot = runtime.snapshot()
    wrong_model = RuntimeSnapshot(
        version=snapshot.version,
        mode=snapshot.mode,
        model_fingerprint="deadbeef-model",
        compiled_fingerprint=snapshot.compiled_fingerprint,
        generation=snapshot.generation,
        state=snapshot.state,
        scene_fingerprint=snapshot.scene_fingerprint,
    )
    with pytest.raises(ValidationError, match="Model 指纹"):
        runtime.restore(wrong_model)

    wrong_compiled = replace(wrong_model, model_fingerprint=snapshot.model_fingerprint, compiled_fingerprint="deadbeef-compiled", checksum="")
    with pytest.raises(ValidationError, match="CompiledModel 指纹"):
        runtime.restore(wrong_compiled)


def test_snapshot_format_distinct_from_project_payload() -> None:
    project = build_template("rc_step")
    with pytest.raises(ValidationError, match="缺少校验和"):
        RuntimeSnapshot.from_payload(project)


def test_snapshot_file_requires_snapshot_object(tmp_path: Path) -> None:
    path = tmp_path / "empty.json"
    path.write_text(json.dumps({"format": "netlab-runtime-snapshot-file/1"}), encoding="utf-8")
    with pytest.raises(ValidationError, match="缺少 snapshot"):
        RuntimeSnapshot.load(path)
