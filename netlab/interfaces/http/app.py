"""HTTP 应用装配入口。

每个 :func:`create_app` 调用都会创建独立的 :class:`AppContainer`，并据此构建
一套独立的 FastAPI 应用。路由只访问 ApplicationServices / NetworkService，
不再在模块导入时创建进程级 SERVICE，也不再把 HTTP 业务交给 netlab.server。
"""
from __future__ import annotations

import json
import os
import signal
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

from ... import __version__, vscode_bridge
from ... import server_project
from ...bootstrap.container import AppContainer
from ...core.common.limits import NetlabError, ValidationError
from ...core.model.templates import template_catalog
from ...plugin_center import bind_plugin_center, reset_plugin_center
from ...plugins.manager import bind_plugin_manager, reset_plugin_manager
from ...server_analysis import build_router as build_analysis_router
from ...server_blocks import build_router as build_blocks_router
from ...server_control import build_router as build_control_router
from ...server_extensions import build_router as build_extensions_router
from ...server_fem import build_router as build_fem_router
from ...server_help import build_router as build_help_router
from ...server_networks import build_router as build_networks_router
from ...server_plotkit import build_router as build_plotkit_router
from ...server_plugin_center import router as plugin_center_router
from ...server_plugins import router as plugins_router
from ...server_preferences import build_router as build_preferences_router
from ...server_scene import build_router as build_scene_router
from ...server_shell import build_router as build_shell_router
from ...server_tools import build_router as build_tools_router
from ...server_workspace import build_router as build_workspace_router
from .scoped import ScopedFem, ScopedService, ScopedWorkspace, bind_container, reset_container
from .security import (
    DESKTOP_BOOTSTRAP_PREFIX,
    DESKTOP_COOKIE_MAX_AGE,
    DESKTOP_COOKIE_NAME,
    DESKTOP_GUARDED_META_PATHS,
    DesktopSession,
    install_desktop_token_guard,
    is_guarded_api_path,
    is_loopback_host,
    token_equals,
)

APP_BUILD = __version__


def _resolve_frontend_dir() -> Path:
    """前端资源目录：环境变量 > NetlabHome/frontend > 包内 static（历史回退）。"""
    override = os.environ.get("NETLAB_FRONTEND_DIR")
    if override:
        return Path(override)
    here = Path(__file__).resolve()
    for cand in (here.parents[3] / "frontend", here.parents[2] / "static"):
        if (cand / "index.html").is_file():
            return cand
    return here.parents[2] / "static"


FRONTEND_DIR = _resolve_frontend_dir()
STATIC_DIR = FRONTEND_DIR


def _json_default(value: Any) -> Any:
    """把 NumPy 标量/数组转成原生类型；其余无法序列化的对象退化为字符串。"""
    if type(value).__module__.split(".")[0] == "numpy":  # pragma: no cover - 取决于数据
        try:
            import numpy as np
        except Exception:
            return str(value)
        if isinstance(value, np.generic):
            return value.item()
        if isinstance(value, np.ndarray):
            return value.tolist()
    if isinstance(value, (set, frozenset)):
        return list(value)
    return str(value)


def fast_json(payload: Any) -> Response:
    """直接产出紧凑 JSON，绕开 FastAPI 的 jsonable_encoder。"""
    body = json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
        default=_json_default,
        allow_nan=False,
    )
    return Response(content=body.encode("utf-8"), media_type="application/json")


def _apply_project(*args: Any, **kwargs: Any) -> dict[str, Any]:
    return server_project.apply_project(*args, **kwargs)


class ShutdownRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: bool = False


class NetworkStateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: str
    network_id: str | None = None
    state_id: str | None = None
    name: str | None = None
    base: bool = False
    source_state_id: str | None = None
    sim: dict[str, Any] | None = None


class StatePrecomputeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state_id: str
    network_id: str | None = None
    seconds: float = 5.0
    dt: float | None = None
    sample_every: int | None = None


class StateCompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state_ids: list[str]
    signals: list[str] | None = None
    network_id: str | None = None


def create_app(
    container: AppContainer | None = None,
    *,
    desktop_session: DesktopSession | None = None,
    workspace_getter: Any = None,
    workspace_setter: Any = None,
    apply_project: Any = None,
    plotkit_state: dict[str, Any] | None = None,
) -> FastAPI:
    """构建一个独立的 NetLab HTTP 应用；同进程多个实例互不共享运行态。"""
    container = container or AppContainer()
    service = ScopedService(container.services.network)
    fem = ScopedFem(container.fem)
    workspace = ScopedWorkspace(workspace_getter)
    apply_project_impl = apply_project or _apply_project
    mounted_state = plotkit_state if plotkit_state is not None else {"mounted": False}

    def _set_workspace(root: Path) -> None:
        container.set_workspace(root)
        if workspace_setter is not None:
            workspace_setter(root)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        container.network.ensure_assembled()
        container.network.ensure_thread()
        container.fem.ensure_thread()
        manager = container.plugin_manager
        manager.scan(load=True)
        issues = manager.required_issues()
        try:
            plotkit_bridge = __import__("netlab.plotkit_bridge", fromlist=["require_ready"])
            plotkit_bridge.require_ready()
        except RuntimeError as exc:
            raise RuntimeError(f"NetLab 启动失败：{exc}") from exc
        if issues:
            detail = "；".join(str(item.get("reason") or item) for item in issues)
            raise RuntimeError(f"NetLab 启动失败：必需插件未就绪：{detail}")
        if not mounted_state.get("mounted"):
            try:
                plotkit_bridge.mount(_app, container.network)
                mounted_state["mounted"] = True
            except Exception:
                pass
        if not mounted_state.get("mounted"):
            raise RuntimeError("NetLab 启动失败：必需插件 netlab.plotkit 已安装但 PlotKit 子应用挂载失败")
        try:
            yield
        finally:
            try:
                plotkit_bridge.stop()
            except Exception:  # pragma: no cover
                pass
            vscode_bridge.shutdown()
            container.dispose()

    app = FastAPI(
        title="Netlab 拓扑网络仿真",
        version="1.0.0",
        description="节点数据流 + 状态空间 + 节点电压法电路求解",
        lifespan=lifespan,
    )
    app.state.container = container
    app.state.services = container.services
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    # 请求级作用域：旧路由模块使用 ScopedService/ScopedFem，不持有具体应用对象。
    @app.middleware("http")
    async def bind_app_scope(request: Request, call_next: Any) -> Any:
        token = bind_container(container)
        manager_token = bind_plugin_manager(container.plugin_manager)
        center_token = bind_plugin_center(container.plugin_center)
        try:
            return await call_next(request)
        finally:
            reset_plugin_center(center_token)
            reset_plugin_manager(manager_token)
            reset_container(token)

    session = desktop_session or DesktopSession(
        token_provider=lambda: os.environ.get("NETLAB_DESKTOP_TOKEN"),
        bootstrap_provider=lambda: os.environ.get("NETLAB_DESKTOP_BOOTSTRAP") or "",
    )
    install_desktop_token_guard(app, session)

    server_project.init(service=service, fem=fem)
    app.include_router(plugin_center_router)
    app.include_router(plugins_router)
    app.include_router(
        build_help_router(
            service=service,
            templates=template_catalog,
            docs_dir=Path(__file__).resolve().parents[2] / "docs",
        )
    )
    app.include_router(server_project.router)
    app.include_router(build_fem_router(fem=fem, fast_json=fast_json))
    app.include_router(build_blocks_router(service=service, current_workspace=workspace))
    app.include_router(build_analysis_router(service=service, current_workspace=workspace))
    app.include_router(build_preferences_router(service=service))
    app.include_router(build_tools_router())
    app.include_router(build_extensions_router(service=service))
    app.include_router(build_control_router(service=service))
    app.include_router(build_networks_router(service=service))
    app.include_router(build_scene_router(service=service, fast_json=fast_json))
    app.include_router(
        build_shell_router(
            service=service,
            fem=fem,
            fast_json=fast_json,
            static_dir=STATIC_DIR,
            app_build=APP_BUILD,
        )
    )
    app.include_router(
        build_workspace_router(
            service=service,
            apply_project=lambda *args, **kwargs: apply_project_impl(*args, **kwargs),
            set_current_workspace=_set_workspace,
        )
    )

    try:  # pragma: no cover - 取决于环境里是否装了 plotkit
        from ... import plotkit_bridge

        mounted_state["mounted"] = plotkit_bridge.mount(app, container.network)
        if not mounted_state["mounted"]:
            plotkit_bridge.mount_fallback(app)
    except Exception:  # pragma: no cover
        mounted_state["mounted"] = False

    def _set_plotkit_mounted(value: bool) -> None:
        mounted_state["mounted"] = value

    app.include_router(
        build_plotkit_router(
            service=service,
            app=app,
            build=APP_BUILD,
            mounted=lambda: bool(mounted_state.get("mounted")),
            set_mounted=_set_plotkit_mounted,
        )
    )

    @app.get("/api/vscode/status")
    def vscode_status(start: bool = Query(default=False)) -> dict[str, Any]:
        return vscode_bridge.status(start_request=start)

    @app.get("/api/network/states")
    def network_states_list(network_id: str | None = None) -> dict[str, Any]:
        return container.services.network.list_states(network_id)

    @app.post("/api/network/state")
    def network_state_action(request: NetworkStateRequest) -> dict[str, Any]:
        svc = container.services.network
        action = (request.action or "").strip()
        network_id = request.network_id
        if action == "create":
            return svc.create_state(request.name, base=request.base, network_id=network_id)
        if action == "duplicate":
            if not request.state_id:
                raise ValidationError("复制状态需要 state_id")
            return svc.duplicate_state(request.state_id, request.name, network_id=network_id)
        if action == "rename":
            if not request.state_id:
                raise ValidationError("重命名状态需要 state_id")
            if request.name is None:
                raise ValidationError("重命名状态需要 name")
            return svc.rename_state(request.state_id, request.name, network_id=network_id)
        if action == "delete":
            if not request.state_id:
                raise ValidationError("删除状态需要 state_id")
            return svc.delete_state(request.state_id, network_id=network_id)
        if action == "set_base":
            if not request.state_id:
                raise ValidationError("设基准需要 state_id")
            return svc.set_base_state(request.state_id, network_id=network_id)
        if action == "update":
            if not request.state_id:
                raise ValidationError("更新状态需要 state_id")
            return svc.update_state(request.state_id, network_id=network_id)
        if action == "apply":
            if not request.state_id:
                raise ValidationError("切换状态需要 state_id")
            return svc.apply_state(request.state_id, network_id=network_id)
        if action == "unify_sim":
            return svc.unify_state_sim(
                network_id=network_id,
                source_state_id=request.source_state_id or request.state_id,
                sim=request.sim,
            )
        raise ValidationError(f"未知的状态操作：{action!r}")

    @app.post("/api/network/state/compare")
    def network_state_compare(request: StateCompareRequest) -> dict[str, Any]:
        return container.services.network.compare_states(
            request.state_ids, request.signals, network_id=request.network_id
        )

    @app.post("/api/network/state/precompute")
    def network_state_precompute(request: StatePrecomputeRequest) -> dict[str, Any]:
        return container.services.network.precompute_state(
            request.state_id,
            network_id=request.network_id,
            seconds=request.seconds,
            dt=request.dt,
            sample_every=request.sample_every,
        )

    @app.get("/api/network/state/cache")
    def network_state_cache(network_id: str | None = None) -> dict[str, Any]:
        return container.services.network.state_cache_status(network_id)

    @app.get("/api/network/state/cache/series")
    def network_state_cache_series(state_id: str, network_id: str | None = None) -> dict[str, Any]:
        return container.services.network.load_state_cache(state_id, network_id=network_id)

    @app.post("/api/shutdown")
    def shutdown(request: ShutdownRequest, http_request: Request) -> dict[str, Any]:
        if not request.confirm:
            raise ValidationError("关闭服务需要 confirm=true")
        if session.token():
            raise ValidationError("桌面模式请直接关闭窗口，不要调用 /api/shutdown")
        client = http_request.client
        host = client.host if client is not None else ""
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise ValidationError("只允许从本机关闭服务")
        container.network.shutdown()
        container.fem.shutdown()

        def terminate() -> None:
            time.sleep(0.4)
            signal.raise_signal(signal.SIGINT)

        threading.Thread(target=terminate, name="netlab-shutdown", daemon=True).start()
        return {"ok": True, "message": "服务正在关闭，端口即将释放"}

    @app.exception_handler(NetlabError)
    async def netlab_error_handler(_request: Request, exc: NetlabError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content={"detail": str(exc)})

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        messages = []
        for error in exc.errors():
            location = ".".join(str(part) for part in error.get("loc", ()))
            messages.append(f"{location}: {error.get('msg', '不合法')}")
        return JSONResponse(
            status_code=422,
            content={"detail": "请求参数不合法：" + "；".join(messages[:5])},
        )

    app.state.plotkit_state = mounted_state
    return app
