"""桌面入口：复用既有 desktop 壳，不复制业务逻辑。"""
from __future__ import annotations


def main(argv: list[str] | None = None) -> int:
    from ...desktop.__main__ import main as desktop_main

    desktop_main()
    return 0
