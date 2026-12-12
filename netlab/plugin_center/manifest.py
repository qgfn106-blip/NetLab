"""插件 manifest 的集中校验：严格版本、依赖范围、配置 schema、权限声明。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..core.common.limits import ValidationError
from ..plugin_api._version import SUPPORTED_PLUGIN_API_MAJORS, is_supported_plugin_api
from ..plugins.manager import PluginManifest
from ..core.semver import is_valid_range
from .configuration import validate_schema


@dataclass(frozen=True)
class ManifestValidation:
    manifest: PluginManifest
    raw: dict[str, Any]
    warnings: tuple[str, ...] = ()


def validate_manifest(
    payload: dict[str, Any],
    *,
    directory_name: str | None = None,
) -> ManifestValidation:
    if not isinstance(payload, dict):
        raise ValidationError("plugin.json 必须是对象")
    manifest = PluginManifest.from_payload(payload)
    warnings: list[str] = []
    if directory_name is not None and manifest.id != directory_name:
        raise ValidationError(
            f"插件目录名必须等于 manifest.id：目录 {directory_name!r}，id {manifest.id!r}"
        )
    if not is_supported_plugin_api(manifest.plugin_api):
        supported = "/".join(map(str, SUPPORTED_PLUGIN_API_MAJORS))
        raise ValidationError(f"plugin_api 必须是 MAJOR.MINOR，且主版本为 {supported}")
    if manifest.netlab:
        if not is_valid_range(manifest.netlab):
            raise ValidationError(f"非法 netlab 版本范围：{manifest.netlab!r}")
    else:
        warnings.append("manifest 未声明 netlab 版本范围，默认视为兼容所有版本")
    for dep_id, dep_range in manifest.dependencies.items():
        if not isinstance(dep_id, str) or not dep_id.strip():
            raise ValidationError("dependencies 的键必须是插件 id")
        if not isinstance(dep_range, str) or not dep_range.strip():
            raise ValidationError(f"依赖 {dep_id} 的版本范围不能为空")
        if not is_valid_range(dep_range):
            raise ValidationError(f"依赖 {dep_id} 的版本范围非法：{dep_range!r}")
    raw_permissions = payload.get("permissions", [])
    if raw_permissions is None:
        raw_permissions = []
    if not isinstance(raw_permissions, list) or any(
        not isinstance(item, str) or not item.strip() for item in raw_permissions
    ):
        raise ValidationError("permissions 必须是字符串数组")
    seen: set[str] = set()
    for item in raw_permissions:
        if item in seen:
            warnings.append(f"permissions 存在重复声明：{item}")
        seen.add(item)
    raw_config = payload.get("configuration", payload.get("config_schema"))
    if raw_config is not None:
        validate_schema(raw_config)
    return ManifestValidation(manifest=manifest, raw=dict(payload), warnings=tuple(warnings))
