"""日志适配：统一 logger 创建，不配置全局根日志。"""
from __future__ import annotations

import logging


def get_logger(name: str = "netlab") -> logging.Logger:
    return logging.getLogger(name)


def configure(level: int = logging.INFO) -> None:
    logging.basicConfig(level=level)
