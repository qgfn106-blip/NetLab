"""Plugin API 版本与 schema 标识的唯一来源。

v1/v2 门面、manifest 校验与打包/插件中心都从这里读取版本，禁止各自硬编码。
"""

from __future__ import annotations

import re

#: 插件 manifest 顶层 schema 标识（与 PluginManifest.from_payload 的校验共用）。
PLUGIN_SCHEMA = "netlab-plugin/1"
PLUGIN_API_VERSION_V1 = "1.0"
PLUGIN_API_VERSION_V2 = "2.0"
LATEST_PLUGIN_API_VERSION = PLUGIN_API_VERSION_V2
SUPPORTED_PLUGIN_API_MAJORS: tuple[int, ...] = (1, 2)

_API_RE = re.compile(r"^(?P<major>\d+)\.(?P<minor>\d+)$")


def parse_plugin_api(value: str) -> tuple[int, int] | None:
    """解析 MAJOR.MINOR；非法返回 None。"""
    match = _API_RE.match(str(value or "").strip())
    if match is None:
        return None
    return int(match.group("major")), int(match.group("minor"))


def is_supported_plugin_api(value: str) -> bool:
    """判断 plugin_api 是否为受支持的 MAJOR.MINOR（主版本在支持列表内）。"""
    parsed = parse_plugin_api(value)
    return parsed is not None and parsed[0] in SUPPORTED_PLUGIN_API_MAJORS
