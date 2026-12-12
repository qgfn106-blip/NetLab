"""Netlab 插件 API 稳定门面。"""

from ._version import (
    LATEST_PLUGIN_API_VERSION,
    PLUGIN_API_VERSION_V1,
    PLUGIN_API_VERSION_V2,
    PLUGIN_SCHEMA,
    SUPPORTED_PLUGIN_API_MAJORS,
    is_supported_plugin_api,
    parse_plugin_api,
)
from . import v1, v2

__all__ = [
    "v1",
    "v2",
    "PLUGIN_SCHEMA",
    "PLUGIN_API_VERSION_V1",
    "PLUGIN_API_VERSION_V2",
    "LATEST_PLUGIN_API_VERSION",
    "SUPPORTED_PLUGIN_API_MAJORS",
    "is_supported_plugin_api",
    "parse_plugin_api",
]
