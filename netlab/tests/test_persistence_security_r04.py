"""R04-08 / R04-11 / R04-24 定向回归测试。

覆盖：
- R04-08 工程 checksum 缺失即视为不可信（不能靠删除字段绕过）；
- R04-11 默认（回环、无 token）run 模式启用 Host/Origin 校验；
- R04-24 持久化读写的路径边界、大小上限与异常包装。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import netlab.core.model.project as project_module
import netlab.core.runtime.runtime as runtime_module
import netlab.run as run_module
from netlab import server
from netlab.core.common.limits import LimitError, ValidationError
from netlab.core.model.project import (
    atomic_write,
    compute_checksum,
    decode_project_bytes,
    load_project,
    load_project_raw,
    verify_checksum,
)
from netlab.core.runtime.runtime import RuntimeSnapshot

FIXTURES = Path(__file__).parent / "fixtures" / "projects"
VALID = FIXTURES / "grid_inverter_avg.netlab"
LEGACY_SCENE = FIXTURES / "legacy" / "scene_json.json"
PROTECTED = "/api/network/states"


def _valid_payload() -> dict:
    payload = decode_project_bytes(VALID.read_bytes())
    assert payload.get("checksum")
    return payload


# ---------------------------------------------------------------------------
# R04-08：缺少 checksum 的工程视为不可信
# ---------------------------------------------------------------------------
def test_valid_fixture_is_signed() -> None:
    assert verify_checksum(_valid_payload())


def test_load_project_rejects_missing_checksum(tmp_path: Path) -> None:
    payload = _valid_payload()
    payload.pop("checksum", None)
    target = tmp_path / "tampered.netlab"
    atomic_write(target, json.dumps(payload, ensure_ascii=False))  # 明文，无 checksum
    with pytest.raises(ValidationError, match="校验和"):
        load_project(target)


def test_load_project_raw_rejects_missing_checksum(tmp_path: Path) -> None:
    payload = _valid_payload()
    payload.pop("checksum", None)
    target = tmp_path / "tampered_raw.netlab"
    atomic_write(target, json.dumps(payload, ensure_ascii=False))
    with pytest.raises(ValidationError, match="校验和"):
        load_project_raw(target)


def test_atomic_write_stamps_checksum_on_dict(tmp_path: Path) -> None:
    payload = _valid_payload()
    payload.pop("checksum", None)
    target = tmp_path / "stamped.netlab"
    atomic_write(target, payload)
    stored = decode_project_bytes(target.read_bytes())
    assert stored.get("checksum")
    assert stored["checksum"] == compute_checksum(stored)
    assert verify_checksum(stored)
    assert load_project(target)["format"] == "netlab-project"


def test_legacy_scene_without_format_still_loads() -> None:
    # 无 format 的旧场景 JSON 走显式 legacy 迁移入口，不受 R04-08 限制。
    loaded = load_project_raw(LEGACY_SCENE)
    assert loaded.get("format") == "netlab-project"


# ---------------------------------------------------------------------------
# R04-24：持久化读写防御（大小上限 / 路径边界 / 异常包装）
# ---------------------------------------------------------------------------
def test_load_project_rejects_oversized_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(project_module, "MAX_PROJECT_FILE_BYTES", 128)
    big = tmp_path / "big.netlab"
    big.write_bytes(b"x" * 256)
    with pytest.raises(LimitError, match="工程文件过大"):
        load_project(big)


def test_load_snapshot_rejects_oversized_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runtime_module, "_MAX_SNAPSHOT_FILE_BYTES", 64)
    big = tmp_path / "big.json"
    big.write_bytes(b"{}\n" * 100)
    with pytest.raises(LimitError, match="过大"):
        RuntimeSnapshot.load(big)


def test_project_path_outside_allowed_roots_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    outside = tmp_path / "outside.netlab"
    outside.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("NETLAB_ALLOWED_ROOTS", str(allowed))
    with pytest.raises(ValidationError, match="允许的根目录"):
        load_project(outside)


def test_snapshot_path_outside_allowed_roots_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("NETLAB_ALLOWED_ROOTS", str(allowed))
    with pytest.raises(ValidationError, match="允许的根目录"):
        RuntimeSnapshot.load(outside)


def _raising_mkstemp(*_args, **_kwargs):
    raise OSError("read-only" if os.name != "nt" else "拒绝访问")


def test_atomic_write_wraps_mkstemp_oserror(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        project_module, "tempfile", SimpleNamespace(mkstemp=_raising_mkstemp)
    )
    with pytest.raises(ValidationError, match="无法写入工程文件"):
        atomic_write(tmp_path / "x.netlab", "data")


def test_snapshot_save_wraps_mkstemp_oserror(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        runtime_module, "tempfile", SimpleNamespace(mkstemp=_raising_mkstemp)
    )
    snapshot = RuntimeSnapshot(
        version="runtime-snapshot/1.0",
        mode="desktop",
        model_fingerprint="model",
        compiled_fingerprint="compiled",
        generation=1,
        state={},
    )
    with pytest.raises(ValidationError, match="无法写入 RuntimeSnapshot 文件"):
        snapshot.save(tmp_path / "snap.json")


def test_atomic_write_does_not_follow_bak_symlink(tmp_path: Path) -> None:
    target = tmp_path / "proj.netlab"
    atomic_write(target, "one")
    sentinel = tmp_path / "sentinel.txt"
    sentinel.write_text("SENTINEL", encoding="utf-8")
    backup = target.with_suffix(target.suffix + ".bak")
    if backup.exists() or backup.is_symlink():
        backup.unlink()
    try:
        os.symlink(sentinel, backup)
    except (OSError, NotImplementedError):
        pytest.skip("当前平台不支持创建符号链接")
    atomic_write(target, "two")
    assert sentinel.read_text(encoding="utf-8") == "SENTINEL"
    assert not backup.is_symlink()
    assert backup.read_text(encoding="utf-8") == "one"


# ---------------------------------------------------------------------------
# R04-11：默认 run 模式（回环 + 无 token）启用 Host/Origin 校验
# ---------------------------------------------------------------------------
def test_enforce_loopback_guard_pure() -> None:
    assert run_module.enforce_loopback_guard("127.0.0.1", None) is True
    assert run_module.enforce_loopback_guard("localhost", None) is True
    assert run_module.enforce_loopback_guard("0.0.0.0", None) is False
    assert run_module.enforce_loopback_guard("127.0.0.1", "tok") is False


def _enable_loopback_guard(
    monkeypatch: pytest.MonkeyPatch, enabled: bool = True
) -> None:
    monkeypatch.setattr(server, "_DESKTOP_TOKEN", None)
    monkeypatch.setattr(server._session, "require_loopback_host", enabled)


def test_loopback_guard_rejects_foreign_host(monkeypatch: pytest.MonkeyPatch) -> None:
    _enable_loopback_guard(monkeypatch)
    client = TestClient(server.app)  # 默认 base_url http://testserver
    assert client.get(PROTECTED).status_code == 403


def test_loopback_guard_allows_loopback_host(monkeypatch: pytest.MonkeyPatch) -> None:
    _enable_loopback_guard(monkeypatch)
    client = TestClient(server.app, base_url="http://127.0.0.1")
    assert client.get(PROTECTED).status_code == 200


def test_loopback_guard_rejects_foreign_origin(monkeypatch: pytest.MonkeyPatch) -> None:
    _enable_loopback_guard(monkeypatch)
    client = TestClient(server.app, base_url="http://127.0.0.1")
    resp = client.get(PROTECTED, headers={"origin": "http://evil.example"})
    assert resp.status_code == 403


def test_loopback_guard_inert_when_not_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    _enable_loopback_guard(monkeypatch, enabled=False)
    client = TestClient(server.app)
    assert client.get(PROTECTED).status_code == 200
