"""工程文件路由域：导出、校验、导入、重试与工程目录登记。

从 ``netlab.server`` 拆出，行为、请求模型与响应结构保持不变。模块级状态
（``_last_project`` / ``_last_project_library``）只属于本进程，供降级工程重试
使用；调用方必须先通过 :func:`init` 注入 ``NetworkContainer`` 与 FEM 实例。
"""

from __future__ import annotations

import copy
import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body
from pydantic import BaseModel, ConfigDict, Field

from ..core.common.limits import ConflictError, ValidationError
from ..core.model import blocklib, extensions
from ..core.model.project import (
    compute_checksum,
    precheck_project,
    project_current_network,
    validate_project,
)
from ..core.model.workspace import load_settings
from ..server_fem import FemConfigUpdateRequest
from ..interfaces.service_scope import ScopedFem, ScopedService

router = APIRouter(tags=["project"])
_LOGGER = logging.getLogger(__name__)
_FEM_CONFIG_FIELDS = tuple(FemConfigUpdateRequest.model_fields)

_service: Any = ScopedService()
_fem: Any = ScopedFem()
_last_project: dict[str, Any] | None = None
_last_project_library: str | None = None


def init(*, service: Any, fem: Any) -> None:
    """把当前应用的服务/FEM 绑定为解析器默认值（每应用调用一次，不覆盖模块单例）。"""
    _service.bind_default(service)
    _fem.bind_default(fem)


def _resolved_fem() -> Any:
    """解析当前应用 FEM；未绑定容器且无默认值时返回 None。"""
    if isinstance(_fem, ScopedFem):
        try:
            return _fem.resolve()
        except RuntimeError:
            return None
    return _fem


class ProjectExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    ui: dict[str, Any] = Field(default_factory=dict)
    blocks: list[dict[str, Any]] = Field(default_factory=list)
    extensions: list[dict[str, Any]] = Field(default_factory=list)
    plugins: list[dict[str, Any]] = Field(default_factory=list)
    created: str | None = None


class ProjectImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project: dict[str, Any]
    trust_extensions: bool = False


class ProjectContextRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = ""


def _extension_payload() -> list[dict[str, Any]]:
    return [
        {
            "kind": item["kind"],
            "type": item["type"],
            "code": item["source"],
            "sha256": item["sha256"],
            "filename": item["filename"],
        }
        for item in extensions.list_extensions()
    ]


def _engine_registry() -> Any:
    """当前服务注入的引擎注册表；未初始化时退回默认注册表（None）。"""
    return getattr(_service, "engine_registry", None)


def _library_path(library: str | None = None) -> Path:
    if library:
        return Path(library).expanduser()
    configured = str(load_settings().get("library_root") or "").strip()
    if configured:
        return Path(configured).expanduser()
    return Path.cwd() / "library"


def _project_payload(request: ProjectExportRequest | None = None) -> dict[str, Any]:
    request = request or ProjectExportRequest()
    extension_items = request.extensions or _extension_payload()
    library = _library_path()

    with _service.lock:
        block_payloads = _service.scene.blocks.export_user()
    blocklib.ensure_blocks(library, block_payloads)
    project = _service.build_project(
        name=request.name,
        fem=_resolved_fem(),
        ui=request.ui,
        extensions=extension_items,
        plugins=request.plugins,
        created=request.created,
        library=str(library),
    )
    if request.blocks:
        project["blocks"] = copy.deepcopy(request.blocks)
        project.pop("checksum", None)
        project["checksum"] = compute_checksum(project)
    return project


def _snapshot_fem_config() -> dict[str, Any] | None:
    """取 FEM 可回填的配置快照；FEM 不在事务内，失败时要手动恢复。"""
    fem = _resolved_fem()
    if fem is None:
        return None
    state = fem.snapshot(include_mesh=False)
    if not isinstance(state, dict):
        return None
    config = state.get("config")
    if isinstance(config, dict):
        return {key: config[key] for key in _FEM_CONFIG_FIELDS if key in config}
    return {key: state[key] for key in _FEM_CONFIG_FIELDS if key in state}


def _restore_fem_config(snapshot: dict[str, Any] | None) -> None:
    fem = _resolved_fem()
    if not snapshot or fem is None:
        return
    fem.apply_config(dict(snapshot))


def apply_project(
    project: dict[str, Any],
    trust_extensions: bool,
    library: str | None = None,
    *,
    allow_fallback: bool = True,
    engine_registry: Any = None,
) -> dict[str, Any]:
    """把已校验工程装进运行中的服务；供导入与打开工程共用。"""
    extension_items = project.get("extensions") or []
    if extension_items and not trust_extensions:
        raise ValidationError(
            "工程包含 Python 扩展代码。扩展会在本进程执行，不是沙箱；"
            "确认来源可信后，使用 trust_extensions=true 重新导入。"
        )
    library = library or str(_library_path())
    registry = engine_registry if engine_registry is not None else _engine_registry()
    # parse → validate → activate → commit：先完成工程校验，只有校验通过的工程
    # 才会触发扩展副作用；激活与后续装载共享同一事务，任一阶段失败都会恢复
    # 扩展注册表，避免失败导入留下全局注册副作用。
    stage = "parse"
    fem_before: dict[str, Any] | None = None
    with extensions.registry_transaction():
        try:
            stage = "validate"
            degraded = None
            # 先做不触发扩展的轻量校验（大小/迁移/checksum），再激活扩展并完整校验。
            # 这样校验和损坏的工程不会执行扩展代码，而合法扩展节点也能通过校验。
            precheck_project(project, require_checksum=True)
            if extension_items:
                stage = "activate"
                extensions.activate_project_extensions(extension_items)
                stage = "validate"
            try:
                project = validate_project(
                    project, library=library, engine_registry=registry
                )
            except ValidationError as exc:
                message = str(exc)
                if not allow_fallback or not any(
                    marker in message
                    for marker in ("缺失", "不存在", "库路径", "模块")
                ):
                    raise
                # D7：缺失时降级只读打开，用占位块顶上；运行与编辑被禁用。
                project = validate_project(
                    project,
                    library=library,
                    allow_degraded=True,
                    engine_registry=registry,
                )
                degraded = project.get("degraded")
            # 先应用 FEM（失败时不破坏当前网络），再载入已通过校验的场景。
            stage = "apply_fem"
            fem_payload = project.get("fem") or {}
            if fem_payload:
                fem_before = _snapshot_fem_config()
                fem = _resolved_fem()
                if fem is not None:
                    fem.apply_config(fem_payload)
            stage = "commit"
            _service.load_project(
                project, library=library, allow_degraded=bool(degraded)
            )
            global _last_project, _last_project_library
            _last_project = copy.deepcopy(project) if degraded else None
            _last_project_library = library
            _LOGGER.info(
                "project import committed: extensions=%d degraded=%s",
                len(extension_items),
                bool(degraded),
            )
            fem = _resolved_fem()
            return {
                "scene": _service.scene.runtime_state(),
                "sim": _service.info(),
                "networks": _service.list_networks(),
                "current": _service.current_id,
                "degraded": _service.degraded,
                "fem": fem.snapshot(include_mesh=False) if fem is not None else None,
                "ui": project.get("ui") or {},
                "blocks": project.get("blocks") or [],
                "extensions": project.get("extensions") or [],
                "project": {
                    "name": project.get("name"),
                    "version": project.get("version"),
                    "created": project.get("created"),
                    "modified": project.get("modified"),
                    "checksum": project.get("checksum"),
                    "trusted_extensions": bool(trust_extensions),
                },
                "migration": {
                    "rails": (project.get("metadata") or {}).get("rails_migration")
                    or [],
                },
            }
        except Exception:
            if fem_before is not None:
                try:
                    _restore_fem_config(fem_before)
                except Exception:
                    _LOGGER.exception("project import failed to restore FEM config")
            _LOGGER.warning(
                "project import failed at stage=%s", stage, exc_info=True
            )
            raise


@router.get("/api/project")
def project_export_get() -> dict[str, Any]:
    return {"project": _project_payload()}


@router.post("/api/project/export")
def project_export(request: ProjectExportRequest) -> dict[str, Any]:
    return {"project": _project_payload(request)}


@router.post("/api/project/validate")
def project_validate(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    library = str(_library_path())
    degraded = None
    try:
        project = validate_project(
            payload, library=library, engine_registry=_engine_registry()
        )
    except ValidationError:
        # 只是看摘要：模块库缺失也应能出摘要，并说明「打开时会是降级只读」。
        project = validate_project(
            payload,
            library=library,
            allow_degraded=True,
            engine_registry=_engine_registry(),
        )
        degraded = project.get("degraded")
    scene = project_current_network(project).get("scene") or {}
    return {
        "ok": True,
        "degraded": degraded,
        "scene": {
            "nodes": len(scene.get("nodes") or []),
            "edges": len(scene.get("edges") or []),
            "mode": scene.get("mode"),
        },
    }


@router.post("/api/project/retry")
def project_retry() -> dict[str, Any]:
    """降级只读工程在补齐库文件后重试：仍缺失 → 409；成功 → 解除只读。"""
    if not _last_project:
        raise ConflictError("当前没有降级打开的工程")
    if not _service.degraded:
        raise ConflictError("当前工程未处于降级只读模式")
    library = _last_project_library or str(_library_path())
    refs = [
        item
        for item in (_last_project.get("blocks") or [])
        if isinstance(item, dict) and "nodes" not in item
    ]
    missing = blocklib.check_refs(library, refs)["missing"]
    if missing:
        raise ConflictError(
            "库文件仍缺失："
            + "、".join(f"{item['id']}@v{item['version']}" for item in missing)
            + "；补回后再重试"
        )
    payload = copy.deepcopy(_last_project)
    payload.pop("degraded", None)
    payload["checksum"] = compute_checksum(payload)
    return apply_project(payload, False, library=library, allow_fallback=False)


@router.post("/api/project/import")
def project_import(request: ProjectImportRequest) -> dict[str, Any]:
    return apply_project(request.project, request.trust_extensions)


@router.post("/api/project/context")
def project_context(request: ProjectContextRequest) -> dict[str, Any]:
    """前端保存/打开工程后登记工程目录，决定 .netlab-states 的落点。"""
    return _service.set_project_dir(request.path)


__all__ = [
    "ProjectContextRequest",
    "ProjectExportRequest",
    "ProjectImportRequest",
    "apply_project",
    "init",
    "router",
]
