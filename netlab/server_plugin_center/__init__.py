"""插件中心 HTTP 路由。

与旧 /api/plugins 兼容接口分离：新接口提供扫描、总览、详情、加载/卸载、
启用/禁用、重载、配置、日志与诊断。路由必须在旧 plugins_router 之前挂载，
否则 /api/plugins/{plugin_id} 会吞掉 /api/plugins/center。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from ..core.common.limits import NotFoundError, ValidationError
from ..plugin_center import get_plugin_center

router = APIRouter(prefix="/api/plugins/center", tags=["plugin-center"])


class ScanRequest(BaseModel):
    load: bool = False


class ToggleRequest(BaseModel):
    enabled: bool


class ConfigUpdateRequest(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)


@router.get("")
def center_overview() -> dict[str, Any]:
    return get_plugin_center().overview()


@router.post("/scan")
def center_scan(request: ScanRequest | None = None) -> dict[str, Any]:
    load = bool(request.load) if request is not None else False
    return get_plugin_center().scan(load=load)


@router.get("/diagnostics")
def center_diagnostics() -> dict[str, Any]:
    return get_plugin_center().diagnostics_report()


@router.get("/logs")
def center_logs(
    plugin_id: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
) -> dict[str, Any]:
    return {"logs": get_plugin_center().log_store.snapshot(plugin_id, limit)}


@router.get("/{plugin_id}")
def center_detail(plugin_id: str) -> dict[str, Any]:
    try:
        return get_plugin_center().detail(plugin_id)
    except KeyError as exc:
        raise NotFoundError(f"插件不存在：{plugin_id}") from exc


@router.post("/{plugin_id}/load")
def center_load(plugin_id: str) -> dict[str, Any]:
    try:
        return get_plugin_center().load(plugin_id)
    except KeyError as exc:
        raise NotFoundError(f"插件不存在：{plugin_id}") from exc
    except ValidationError:
        raise
    except Exception as exc:
        raise ValidationError(str(exc)) from exc


@router.post("/{plugin_id}/unload")
def center_unload(plugin_id: str) -> dict[str, Any]:
    try:
        return get_plugin_center().unload(plugin_id)
    except KeyError as exc:
        raise NotFoundError(f"插件不存在：{plugin_id}") from exc
    except ValidationError:
        raise
    except Exception as exc:
        raise ValidationError(str(exc)) from exc


@router.post("/{plugin_id}/enable")
def center_enable(plugin_id: str, request: ToggleRequest) -> dict[str, Any]:
    try:
        return get_plugin_center().enable(plugin_id, request.enabled)
    except KeyError as exc:
        raise NotFoundError(f"插件不存在：{plugin_id}") from exc
    except ValidationError:
        raise
    except Exception as exc:
        raise ValidationError(str(exc)) from exc


@router.post("/{plugin_id}/reload")
def center_reload(plugin_id: str) -> dict[str, Any]:
    try:
        return get_plugin_center().reload(plugin_id)
    except KeyError as exc:
        raise NotFoundError(f"插件不存在：{plugin_id}") from exc
    except ValidationError:
        raise
    except Exception as exc:
        raise ValidationError(str(exc)) from exc


@router.delete("/{plugin_id}")
def center_uninstall(plugin_id: str, cascade: bool = Query(default=False)) -> dict[str, Any]:
    try:
        return get_plugin_center().uninstall(plugin_id, cascade=cascade)
    except KeyError as exc:
        raise NotFoundError(f"插件不存在：{plugin_id}") from exc
    except ValidationError:
        raise
    except Exception as exc:
        raise ValidationError(str(exc)) from exc


@router.get("/{plugin_id}/config")
def center_config(plugin_id: str) -> dict[str, Any]:
    try:
        return get_plugin_center().detail(plugin_id)["configuration"]
    except KeyError as exc:
        raise NotFoundError(f"插件不存在：{plugin_id}") from exc


@router.put("/{plugin_id}/config")
def center_update_config(plugin_id: str, request: ConfigUpdateRequest) -> dict[str, Any]:
    try:
        return get_plugin_center().update_config(plugin_id, request.values)
    except KeyError as exc:
        raise NotFoundError(f"插件不存在：{plugin_id}") from exc
    except ValidationError:
        raise
    except Exception as exc:
        raise ValidationError(str(exc)) from exc


@router.get("/{plugin_id}/diagnostics")
def center_plugin_diagnostics(plugin_id: str) -> dict[str, Any]:
    try:
        return get_plugin_center().diagnostics_report(plugin_id)
    except KeyError as exc:
        raise NotFoundError(f"插件不存在：{plugin_id}") from exc


def build_router() -> APIRouter:
    return router
