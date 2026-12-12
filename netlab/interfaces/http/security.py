"""桌面 token / bootstrap 守卫。

从 netlab.server 抽出，供应用工厂为每个 FastAPI 实例独立安装。桌面启动器
仍可把 _DESKTOP_TOKEN 等模块级设置作为 provider 传入，以保持旧测试的
monkeypatch 行为。
"""

from __future__ import annotations

import secrets
import threading
from dataclasses import dataclass
from typing import Any, Callable
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse

DESKTOP_BOOTSTRAP_PREFIX = "/__desktop_session__/"
DESKTOP_COOKIE_NAME = "netlab_desktop_token"
DESKTOP_COOKIE_MAX_AGE = 8 * 60 * 60
DESKTOP_GUARDED_META_PATHS = frozenset(
    {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}
)
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def token_equals(supplied: str, expected: str) -> bool:
    """常量时间比较任意字符串；非 ASCII 头/路径不能把中间件打成 500。"""
    if not supplied or not expected:
        return False
    return secrets.compare_digest(
        supplied.encode("utf-8", "surrogateescape"),
        expected.encode("utf-8", "surrogateescape"),
    )


def is_loopback_host(value: str) -> bool:
    """判断 Host/Origin 是否指向本机回环地址（防 DNS rebinding）。"""
    text = (value or "").strip()
    if not text:
        return False
    try:
        hostname = urlsplit(f"//{text}").hostname
    except ValueError:
        return False
    return hostname in _LOOPBACK_HOSTS


def is_guarded_api_path(path: str) -> bool:
    """桌面 token 需要覆盖的 API 路径。"""
    return (
        path.startswith("/api/")
        or path == "/plotkit/api"
        or path.startswith("/plotkit/api/")
        or path in DESKTOP_GUARDED_META_PATHS
    )


@dataclass
class DesktopSession:
    """一个应用的桌面会话设置；bootstrap nonce 是一次性状态。"""

    token_provider: Callable[[], str | None] | None = None
    bootstrap_provider: Callable[[], str] | None = None
    bootstrap_setter: Callable[[str], None] | None = None
    # 无 token 的回环默认模式下，仍要求 Host/Origin 指向本机（R04-11）。
    require_loopback_host: bool = False

    def __post_init__(self) -> None:
        self._lock = threading.Lock()
        self._token_provider = self.token_provider or (lambda: None)
        self._bootstrap_provider = self.bootstrap_provider or (lambda: "")
        self._bootstrap_setter = self.bootstrap_setter or (lambda _value: None)

    def token(self) -> str | None:
        return self._token_provider()

    def bootstrap(self) -> str:
        return self._bootstrap_provider()

    def consume_bootstrap(self, supplied: str) -> bool:
        with self._lock:
            expected = self.bootstrap()
            if not token_equals(supplied, expected):
                return False
            self._bootstrap_setter("")
            return True


def install_desktop_token_guard(app: FastAPI, session: DesktopSession) -> None:
    """给应用安装宿主与 PlotKit 子应用共用的桌面 token 中间件。"""

    @app.middleware("http")
    async def desktop_token_guard(request: Request, call_next: Any) -> Any:
        path = request.url.path
        token = session.token()
        if (
            not token
            and session.require_loopback_host
            and is_guarded_api_path(path)
        ):
            # 无 token 的回环默认模式也校验 Host/Origin，防 DNS rebinding（R04-11）。
            if not is_loopback_host(request.headers.get("host", "")):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "拒绝非本机 Host 访问（防 DNS rebinding）"},
                )
            origin = request.headers.get("origin", "")
            if origin:
                try:
                    origin_host = urlsplit(origin).netloc
                except ValueError:
                    origin_host = ""
                if origin_host and not is_loopback_host(origin_host):
                    return JSONResponse(
                        status_code=403,
                        content={"detail": "拒绝非本机 Origin 访问（防 DNS rebinding）"},
                    )
        if token and path.startswith(DESKTOP_BOOTSTRAP_PREFIX):
            # bootstrap 只在真正的本机页面打开时生效：恶意网页用 DNS rebinding
            # 指向 127.0.0.1 时 Host/Origin 仍是外部域名，必须拒绝且不能消耗 nonce。
            if not is_loopback_host(request.headers.get("host", "")):
                return JSONResponse(
                    status_code=404,
                    content={"detail": "桌面会话 bootstrap 仅限本机访问"},
                )
            origin = request.headers.get("origin", "")
            if origin:
                try:
                    origin_host = urlsplit(origin).netloc
                except ValueError:
                    origin_host = ""
                if not is_loopback_host(origin_host):
                    return JSONResponse(
                        status_code=404,
                        content={"detail": "桌面会话 bootstrap 仅限本机访问"},
                    )
            supplied_bootstrap = path[len(DESKTOP_BOOTSTRAP_PREFIX):]
            if session.consume_bootstrap(supplied_bootstrap):
                response = RedirectResponse(url="/", status_code=303)
                response.set_cookie(
                    DESKTOP_COOKIE_NAME,
                    token,
                    path="/",
                    httponly=True,
                    samesite="strict",
                    secure=True,
                    max_age=DESKTOP_COOKIE_MAX_AGE,
                )
                return response
            return JSONResponse(
                status_code=404,
                content={"detail": "桌面会话 bootstrap 无效或已使用"},
            )
        supplied = request.headers.get("x-netlab-token") or request.cookies.get(
            DESKTOP_COOKIE_NAME
        ) or ""
        if (
            token
            and is_guarded_api_path(path)
            and path != "/api/health"
            and not token_equals(supplied, token)
        ):
            return JSONResponse(
                status_code=403,
                content={"detail": "桌面会话 token 无效，请从桌面窗口打开页面"},
            )
        return await call_next(request)


__all__ = [
    "DESKTOP_BOOTSTRAP_PREFIX",
    "DESKTOP_COOKIE_MAX_AGE",
    "DESKTOP_COOKIE_NAME",
    "DESKTOP_GUARDED_META_PATHS",
    "DesktopSession",
    "install_desktop_token_guard",
    "is_guarded_api_path",
    "is_loopback_host",
    "token_equals",
]
