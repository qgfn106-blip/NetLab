"""扩展导入事务：失败回滚、成功单次提交、重复导入幂等。"""

from __future__ import annotations

import hashlib
import logging

import pytest

from netlab.core.compute.computes import COMPUTE_SPECS
from netlab.core.compute.methods import METHOD_SPECS
from netlab.core.model import extensions
from netlab.core.model.project import compute_checksum, migrate_project

NODE_CODE = """
@node(
    kind="user.tx_gain",
    label="事务增益",
    params=[Param("gain", "增益", "float", 2.0)],
    outputs=("voltage",),
)
def compute(ctx):
    return {"voltage": float(ctx.params["gain"])}
"""


@pytest.fixture(autouse=True)
def _clean_extensions():
    extensions.reset()
    yield
    extensions.reset()


def _extension_project(client, *, code: str = NODE_CODE) -> dict:
    project = client.post("/api/project/export", json={}).json()["project"]
    project = migrate_project(project)
    project["extensions"] = [
        {
            "kind": "user.tx_gain",
            "type": "node",
            "code": code,
            "sha256": hashlib.sha256(code.encode("utf-8")).hexdigest(),
        }
    ]
    project["checksum"] = compute_checksum(project)
    return project


def _spec_meta(spec) -> tuple:
    return (
        spec.kind,
        spec.label,
        spec.group,
        spec.description,
        spec.params,
        spec.outputs,
        spec.notes,
        getattr(spec, "formula", ""),
        spec.editable,
        spec.builtin,
        getattr(spec, "addable", None),
    )


def _registry_snapshot() -> tuple[dict, dict, set[str]]:
    return (
        {kind: _spec_meta(spec) for kind, spec in COMPUTE_SPECS.items()},
        {kind: _spec_meta(spec) for kind, spec in METHOD_SPECS.items()},
        set(extensions.used_kinds()),
    )


def test_extension_import_success_commits_once(client, caplog):
    caplog.set_level(logging.INFO, logger="netlab.server_project")
    project = _extension_project(client)
    before = _registry_snapshot()
    response = client.post(
        "/api/project/import",
        json={"project": project, "trust_extensions": True},
    )
    assert response.status_code == 200, response.text
    assert "user.tx_gain" in COMPUTE_SPECS
    assert "user.tx_gain" in extensions.used_kinds()
    assert before[2] == set()
    commits = [
        record
        for record in caplog.records
        if "project import committed" in record.getMessage()
    ]
    assert len(commits) == 1


def test_extension_import_validate_failure_rolls_back_registry(client, caplog):
    caplog.set_level(logging.WARNING, logger="netlab.server_project")
    project = _extension_project(client)
    project["checksum"] = "0" * 64
    before = _registry_snapshot()
    response = client.post(
        "/api/project/import",
        json={"project": project, "trust_extensions": True},
    )
    assert response.status_code in (400, 422), response.text
    assert _registry_snapshot() == before
    assert "user.tx_gain" not in extensions.used_kinds()
    assert any(
        "stage=validate" in record.getMessage() for record in caplog.records
    )


def test_extension_import_activation_failure_rolls_back_registry(client, caplog):
    caplog.set_level(logging.WARNING, logger="netlab.server_project")
    project = _extension_project(client, code="x = 1\n")
    before = _registry_snapshot()
    response = client.post(
        "/api/project/import",
        json={"project": project, "trust_extensions": True},
    )
    assert response.status_code in (400, 422), response.text
    assert _registry_snapshot() == before
    assert any(
        "stage=activate" in record.getMessage() for record in caplog.records
    )


def test_extension_import_is_idempotent(client):
    project = _extension_project(client)
    first = client.post(
        "/api/project/import",
        json={"project": project, "trust_extensions": True},
    )
    assert first.status_code == 200, first.text
    after_first = _registry_snapshot()
    second = client.post(
        "/api/project/import",
        json={"project": project, "trust_extensions": True},
    )
    assert second.status_code == 200, second.text
    assert _registry_snapshot() == after_first
    assert extensions.used_kinds() == {"user.tx_gain"}


def test_registry_transaction_restores_on_nested_error():
    extensions.activate_code(NODE_CODE, filename="<before>")
    before = _registry_snapshot()
    try:
        with extensions.registry_transaction():
            extensions.activate_code(
                NODE_CODE.replace("user.tx_gain", "user.tx_gain2"),
                filename="<inside>",
            )
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    else:  # pragma: no cover
        raise AssertionError("expected RuntimeError")
    assert _registry_snapshot() == before
    assert "user.tx_gain2" not in extensions.used_kinds()


class _ExplodingDict(dict):
    def update(self, *args, **kwargs):  # pragma: no cover - 不应被调用
        raise AssertionError("restore must not mutate a non-plain registry")


def test_registry_transaction_rejects_replaced_container_before_writing(monkeypatch):
    """S6：注册表被替换成 dict 子类时，事务在写入前失败，不留半提交状态。"""
    original = extensions.COMPUTE_SPECS
    replacement = _ExplodingDict(original)
    monkeypatch.setattr(extensions, "COMPUTE_SPECS", replacement)

    with pytest.raises(RuntimeError, match="普通 dict"):
        with extensions.registry_transaction():
            raise AssertionError("transaction body must not run")
    assert dict(replacement) == dict(original)


def test_restore_checks_all_registries_before_clearing_any(monkeypatch):
    """S6：回滚先校验三张表，第二张不合规时第一张也不能被清空。"""
    snapshot = extensions._snapshot_registry()
    original_computes = dict(extensions.COMPUTE_SPECS)
    original_registry = dict(extensions._REGISTRY)
    monkeypatch.setattr(
        extensions, "METHOD_SPECS", _ExplodingDict(extensions.METHOD_SPECS)
    )

    with pytest.raises(RuntimeError, match="普通 dict"):
        extensions._restore_registry(snapshot)
    assert dict(extensions.COMPUTE_SPECS) == original_computes
    assert dict(extensions._REGISTRY) == original_registry


def test_extension_import_with_extension_node_succeeds(client):
    """R04-02/R04-09: 合法扩展节点必须先激活扩展再完整校验，不能被误拒。"""
    project = _extension_project(client)
    scene = project["networks"][0]["scene"]
    scene["nodes"].append(
        {
            "id": "a20000000001",
            "name": "事务增益",
            "kind": "user.tx_gain",
            "position": {"x": 0.0, "y": 0.0},
            "params": {"gain": 3.0},
        }
    )
    project["checksum"] = compute_checksum(project)
    response = client.post(
        "/api/project/import",
        json={"project": project, "trust_extensions": True},
    )
    assert response.status_code == 200, response.text
    kinds = [node["kind"] for node in response.json()["scene"]["nodes"]]
    assert "user.tx_gain" in kinds


def test_import_rejects_modern_project_without_checksum(client):
    """R04-08: 现代工程缺失 checksum 时不得走 verify_checksum 的放行分支。"""
    project = _extension_project(client)
    project.pop("checksum", None)
    response = client.post(
        "/api/project/import",
        json={"project": project, "trust_extensions": True},
    )
    assert response.status_code in (400, 422), response.text
    assert "校验和" in response.text


def test_bad_project_does_not_execute_extensions(client, monkeypatch):
    """R04-09: 校验未通过的坏工程不得触发扩展激活（副作用不可回滚）。"""
    import netlab.server_project as server_project

    calls: list = []

    def _spy(items):
        calls.append(items)
        return []

    monkeypatch.setattr(
        server_project.extensions, "activate_project_extensions", _spy
    )
    project = _extension_project(client)
    project["checksum"] = "0" * 64
    response = client.post(
        "/api/project/import",
        json={"project": project, "trust_extensions": True},
    )
    assert response.status_code in (400, 422), response.text
    assert calls == [], "坏工程不应触发扩展激活副作用"
