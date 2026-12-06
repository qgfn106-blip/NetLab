"""兼容层：保留 `netlab.server:app` / `SERVICE` / `FEM` 等旧导入路径。

HTTP 应用装配已经迁到 :mod:`netlab.interfaces.http.app`；本模块只构造一个
进程默认 AppContainer 并把它适配成旧模块变量。生产代码和测试不得再依赖
这里的模块级 SERVICE 作为业务权威，新代码应通过 bootstrap.create_http_app()
或 ApplicationServices 获取应用服务。
"""
from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any

from . import __version__, vscode_bridge
from .bootstrap.container import AppContainer
from .core.model.templates import build_template, template_catalog  # noqa: F401
from .interfaces.http.app import (
    APP_BUILD,
    FRONTEND_DIR,
    STATIC_DIR,
    create_app as _create_http_app,
    fast_json,
)
from .interfaces.http.security import DesktopSession
from .server_plotkit import precompute_step_dt  # noqa: F401

_CONTAINER = AppContainer()
SERVICE_ENGINE_REGISTRY = _CONTAINER.engine_registry
SERVICE = _CONTAINER.network
FEM = _CONTAINER.fem

CURRENT_WORKSPACE: Path | None = None
LAST_PROJECT: dict[str, Any] | None = None
LAST_PROJECT_LIBRARY: str | None = None

_DESKTOP_TOKEN = os.environ.get("NETLAB_DESKTOP_TOKEN")
DESKTOP_BOOTSTRAP_PREFIX = "/__desktop_session__/"
_DESKTOP_BOOTSTRAP = os.environ.get("NETLAB_DESKTOP_BOOTSTRAP") or ""
_DESKTOP_BOOTSTRAP_LOCK = threading.Lock()


def _set_current_workspace(root: Path) -> None:
    global CURRENT_WORKSPACE
    CURRENT_WORKSPACE = root
    _CONTAINER.set_workspace(root)


def _apply_project(*args: Any, **kwargs: Any) -> dict[str, Any]:
    from . import server_project

    return server_project.apply_project(*args, **kwargs)


def _get_workspace() -> Path | None:
    return CURRENT_WORKSPACE if CURRENT_WORKSPACE is not None else _CONTAINER.workspace


def _set_bootstrap(value: str) -> None:
    global _DESKTOP_BOOTSTRAP
    _DESKTOP_BOOTSTRAP = value


def _set_plotkit_mounted(value: bool) -> None:
    global PLOTKIT_MOUNTED
    PLOTKIT_MOUNTED = bool(value)


_session = DesktopSession(
    token_provider=lambda: _DESKTOP_TOKEN,
    bootstrap_provider=lambda: _DESKTOP_BOOTSTRAP,
    bootstrap_setter=_set_bootstrap,
)

app = _create_http_app(
    container=_CONTAINER,
    desktop_session=_session,
    workspace_getter=_get_workspace,
    workspace_setter=_set_current_workspace,
    apply_project=lambda *args, **kwargs: _apply_project(*args, **kwargs),
)
PLOTKIT_MOUNTED = bool((getattr(app.state, "plotkit_state", {}) or {}).get("mounted"))


def get_app() -> Any:
    """兼容旧入口；返回进程默认应用。"""
    return app
