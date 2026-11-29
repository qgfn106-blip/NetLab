"""只读插件扫描器：只读 plugin.json，绝不 import 或执行插件代码。

扫描结果用于插件中心的列表、依赖解析和诊断；真正的加载/卸载仍由
PluginManager 负责，两者职责分离。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .. import __version__ as NETLAB_VERSION
from ..core.common.limits import NetlabError
from ..core.model.plugins import MAX_MANIFEST_BYTES
from ..core.semver import satisfies
from .manifest import validate_manifest

STATUS_READY = "ready"
STATUS_MISSING_MANIFEST = "missing_manifest"
STATUS_INVALID = "invalid"
STATUS_DUPLICATE = "duplicate"
STATUS_INCOMPATIBLE = "incompatible"


@dataclass
class ScannedPlugin:
    directory: str
    path: str
    plugin_id: str | None = None
    status: str = STATUS_INVALID
    manifest: dict[str, Any] | None = None
    raw: dict[str, Any] | None = None
    issues: list[dict[str, Any]] = field(default_factory=list)
    manifest_hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "directory": self.directory,
            "path": self.path,
            "plugin_id": self.plugin_id,
            "status": self.status,
            "manifest": self.manifest,
            "raw": self.raw,
            "issues": list(self.issues),
            "manifest_hash": self.manifest_hash,
        }


def _issue(code: str, message: str, *, severity: str = "error", **extra: Any) -> dict[str, Any]:
    return {"code": code, "severity": severity, "message": message, **extra}


class PluginScanner:
    def __init__(self, root: str | Path, *, host_version: str = NETLAB_VERSION) -> None:
        self.root = Path(root)
        self.host_version = host_version

    def scan(self) -> dict[str, Any]:
        plugins: list[ScannedPlugin] = []
        if not self.root.is_dir():
            return {
                "root": str(self.root),
                "plugins": [],
                "issues": [
                    _issue("plugin_root_missing", f"插件目录不存在：{self.root}", severity="warning")
                ],
                "summary": {"total": 0, "ready": 0, "invalid": 0, "duplicate": 0},
            }
        for entry in sorted(self.root.iterdir(), key=lambda item: item.name):
            if not entry.is_dir() or entry.name.startswith("."):
                continue
            if entry.is_symlink():
                plugins.append(
                    ScannedPlugin(
                        directory=entry.name,
                        path=str(entry),
                        status=STATUS_INVALID,
                        issues=[_issue("symlink_skipped", "跳过符号链接插件目录")],
                    )
                )
                continue
            plugins.append(self._scan_one(entry))
        self._mark_duplicates(plugins)
        counts: dict[str, int] = {}
        for item in plugins:
            counts[item.status] = counts.get(item.status, 0) + 1
        issues = [issue for item in plugins for issue in item.issues]
        return {
            "root": str(self.root),
            "plugins": [item.to_dict() for item in plugins],
            "issues": issues,
            "summary": {
                "total": len(plugins),
                "ready": counts.get(STATUS_READY, 0),
                "invalid": sum(
                    count
                    for status, count in counts.items()
                    if status in (STATUS_INVALID, STATUS_MISSING_MANIFEST)
                ),
                "duplicate": counts.get(STATUS_DUPLICATE, 0),
                "incompatible": counts.get(STATUS_INCOMPATIBLE, 0),
            },
        }

    def _scan_one(self, directory: Path) -> ScannedPlugin:
        result = ScannedPlugin(directory=directory.name, path=str(directory))
        manifest_path = directory / "plugin.json"
        if not manifest_path.is_file():
            result.status = STATUS_MISSING_MANIFEST
            result.issues.append(
                _issue("manifest_missing", "缺少 plugin.json", severity="error")
            )
            return result
        try:
            raw_bytes = manifest_path.read_bytes()
        except OSError as exc:
            result.status = STATUS_INVALID
            result.issues.append(_issue("manifest_unreadable", f"读取 plugin.json 失败：{exc}"))
            return result
        result.manifest_hash = hashlib.sha256(raw_bytes).hexdigest()
        if len(raw_bytes) > MAX_MANIFEST_BYTES:
            result.status = STATUS_INVALID
            result.issues.append(
                _issue(
                    "manifest_too_large",
                    f"plugin.json 超过上限 {MAX_MANIFEST_BYTES} 字节",
                )
            )
            return result
        try:
            payload = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            result.status = STATUS_INVALID
            result.issues.append(_issue("manifest_json", f"plugin.json 不是合法 JSON：{exc}"))
            return result
        result.raw = payload if isinstance(payload, dict) else None
        try:
            validation = validate_manifest(payload)
        except NetlabError as exc:
            result.status = STATUS_INVALID
            result.issues.append(_issue("manifest_invalid", str(exc)))
            return result
        result.plugin_id = validation.manifest.id
        result.manifest = validation.manifest.to_payload()
        if validation.manifest.id != directory.name:
            result.status = STATUS_INVALID
            result.issues.append(
                _issue(
                    "directory_name_mismatch",
                    f"插件目录名必须等于 manifest.id：目录 {directory.name!r}，id {validation.manifest.id!r}",
                )
            )
        for warning in validation.warnings:
            result.issues.append(_issue("manifest_warning", warning, severity="warning"))
        if validation.manifest.netlab and not satisfies(
            self.host_version, validation.manifest.netlab
        ):
            result.status = STATUS_INCOMPATIBLE
            result.issues.append(
                _issue(
                    "netlab_incompatible",
                    f"插件要求 NetLab {validation.manifest.netlab}，当前 {self.host_version}",
                )
            )
            return result
        result.status = STATUS_READY
        return result

    @staticmethod
    def _mark_duplicates(plugins: list[ScannedPlugin]) -> None:
        seen: dict[str, list[ScannedPlugin]] = {}
        for item in plugins:
            if item.plugin_id:
                seen.setdefault(item.plugin_id, []).append(item)
        for plugin_id, items in seen.items():
            if len(items) < 2:
                continue
            directories = [item.directory for item in items]
            for item in items:
                item.status = STATUS_DUPLICATE
                item.issues.append(
                    _issue(
                        "duplicate_id",
                        f"插件 id {plugin_id!r} 重复，目录：{', '.join(directories)}",
                    )
                )
