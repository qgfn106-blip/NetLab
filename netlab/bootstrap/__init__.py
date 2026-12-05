"""Bootstrap：唯一组装根，按依赖方向创建应用服务与界面适配器。"""
from __future__ import annotations

from typing import Any


def create_application_services() -> Any:
    from ..application.services import ApplicationServices

    return ApplicationServices()


def create_http_app() -> Any:
    from ..interfaces.http.app import create_app

    return create_app()


def run_desktop(argv: list[str] | None = None) -> int:
    from ..interfaces.desktop import main

    return main(argv)


def run_cli(argv: list[str] | None = None) -> int:
    from ..interfaces.cli import main

    return main(argv)
