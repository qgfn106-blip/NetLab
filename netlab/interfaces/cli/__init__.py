"""CLI 入口：只做参数解析与用例调用。"""
from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in {"-h", "--help"}:
        print("netlab: 使用 netlab.interfaces.desktop 启动桌面，或 python -m netlab.server 启动 HTTP。")
        return 0
    print("未知命令: " + args[0])
    return 2
