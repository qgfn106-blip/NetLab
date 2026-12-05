"""兼容层：插件管理器已迁至 netlab.plugins.manager。"""
from __future__ import annotations

from ...plugins import manager as _manager
from ...plugins.manager import *  # noqa: F401,F403

PLUGIN_ROOT = _manager.PLUGIN_ROOT
LOCKFILE_NAME = _manager.LOCKFILE_NAME
MAX_MANIFEST_BYTES = _manager.MAX_MANIFEST_BYTES
REQUIRED_PLUGIN_IDS = _manager.REQUIRED_PLUGIN_IDS


def __getattr__(name: str):
    return getattr(_manager, name)
