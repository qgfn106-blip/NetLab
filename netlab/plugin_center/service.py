"""插件中心服务：聚合只读扫描、依赖解析、权限、配置、诊断与 PluginManager。"""

from __future__ import annotations

import contextvars
import shutil
import time
from pathlib import Path
from typing import Any

from ..core.common.limits import ValidationError
from ..plugin_api._version import LATEST_PLUGIN_API_VERSION, PLUGIN_API_VERSION_V1
from ..plugins.manager import REQUIRED_PLUGIN_IDS, PluginManager, get_plugin_manager
from ..plugins.security import security_capabilities
from .configuration import ConfigurationManager, schema_from_manifest, validate_schema
from .dependencies import DependencyResolver
from .diagnostics import DiagnosticService, PluginLogStore
from .manifest import validate_manifest
from .permissions import PermissionManager
from .scanner import PluginScanner


# Plugin SPI 正式策略（3.x 系列）：v2 是正式接口；v1 进入弃用兼容期，
# 计划在 4.0.0 移除。历史 v0–v7 指 Project Schema，不适用于插件 API。
def _api_major(version: str) -> str:
    return str(version).split(".", 1)[0]


_PLUGIN_API_POLICY = (
    (_api_major(LATEST_PLUGIN_API_VERSION), "current", "正式插件 API", ""),
    (_api_major(PLUGIN_API_VERSION_V1), "deprecated", "兼容接口，计划在 NetLab 4.0.0 移除", "4.0.0"),
)


def plugin_api_compatibility(plugin_api: str) -> dict[str, Any]:
    raw = str(plugin_api or "").strip()
    major = raw.split(".", 1)[0]
    for version, status, message, removal in _PLUGIN_API_POLICY:
        if major == version:
            return {
                "plugin_api": raw,
                "status": status,
                "message": message,
                "removal_version": removal,
            }
    return {
        "plugin_api": raw,
        "status": "unsupported",
        "message": "不支持的插件 API 主版本",
        "removal_version": "",
    }


class PluginCenterService:
    def __init__(
        self,
        manager: PluginManager | None = None,
        *,
        scanner: PluginScanner | None = None,
        resolver: DependencyResolver | None = None,
        configuration: ConfigurationManager | None = None,
        permissions: PermissionManager | None = None,
        diagnostics: DiagnosticService | None = None,
        log_store: PluginLogStore | None = None,
    ) -> None:
        self.manager = manager or get_plugin_manager()
        self.scanner = scanner or PluginScanner(self.manager.root, host_version=self.manager.host_version)
        self.resolver = resolver or DependencyResolver()
        self.configuration = configuration or ConfigurationManager(self.manager.data_root)
        self.permissions = permissions or PermissionManager()
        self.log_store = log_store or PluginLogStore().install()
        self.diagnostics = diagnostics or DiagnosticService(
            self.manager, self.log_store, plugin_root=self.manager.root
        )

    # ---- 扫描与总览 -----------------------------------------------------
    def scan(self, *, load: bool = False) -> dict[str, Any]:
        self.manager.scan(load=load)
        scanned = self.scanner.scan()
        records = {
            plugin_id: record.summary()
            for plugin_id, record in self.manager.records().items()
        }
        for item in scanned["plugins"]:
            plugin_id = item.get("plugin_id")
            record = records.get(plugin_id) if plugin_id else None
            if record is not None and item["status"] == "ready":
                item["status"] = record["status"]
            item["record"] = record
            item["required"] = bool(plugin_id in REQUIRED_PLUGIN_IDS)
        resolution = self.resolver.resolve(
            scanned["plugins"], required_ids=REQUIRED_PLUGIN_IDS
        )
        for item in scanned["plugins"]:
            plugin_id = item.get("plugin_id")
            item["dependency_issues"] = [
                issue for issue in resolution["issues"] if issue.get("plugin_id") == plugin_id
            ]
            item["dependencies_detail"] = resolution["dependencies"].get(plugin_id, [])
            item["dependents"] = resolution["dependents"].get(plugin_id, [])
        counts: dict[str, int] = {}
        for item in scanned["plugins"]:
            counts[item["status"]] = counts.get(item["status"], 0) + 1
        scanned["summary"] = {
            "total": len(scanned["plugins"]),
            "loaded": counts.get("loaded", 0),
            "ready": counts.get("ready", 0) + counts.get("discovered", 0),
            "disabled": counts.get("disabled", 0),
            "error": counts.get("error", 0),
            "incompatible": counts.get("incompatible", 0),
            "invalid": counts.get("invalid", 0) + counts.get("missing_manifest", 0),
            "duplicate": counts.get("duplicate", 0),
        }
        scanned["dependency_issues"] = resolution["issues"]
        scanned["cycles"] = resolution["cycles"]
        scanned["order"] = resolution["order"]
        return scanned

    def overview(self) -> dict[str, Any]:
        scan = self.scan(load=False)
        return {
            "root": scan["root"],
            "host_version": self.manager.host_version,
            "summary": scan["summary"],
            "dependency_issues": scan["dependency_issues"],
            "cycles": scan["cycles"],
            "required_issues": self.manager.required_issues(),
            "environment": self.diagnostics.environment(),
            "security": security_capabilities(),
        }

    def _find_scanned(self, plugin_id: str, scan: dict[str, Any] | None = None) -> dict[str, Any] | None:
        data = scan or self.scan(load=False)
        for item in data["plugins"]:
            if item.get("plugin_id") == plugin_id:
                return item
        return None

    # ---- 详情 -----------------------------------------------------------
    def detail(self, plugin_id: str) -> dict[str, Any]:
        scan = self.scan(load=False)
        item = self._find_scanned(plugin_id, scan)
        record = self.manager.get_record(plugin_id)
        if item is None and record is None:
            raise KeyError(plugin_id)
        raw_manifest = (item or {}).get("raw") or (
            record.manifest.to_payload() if record is not None else {}
        )
        summary = record.summary() if record is not None else {}
        permissions = self.permissions.describe(
            (record.manifest.permissions if record is not None else raw_manifest.get("permissions", []))
        )
        configuration = self.configuration.load(plugin_id, raw_manifest)
        resolution = self.resolver.resolve(scan["plugins"], required_ids=REQUIRED_PLUGIN_IDS)
        dependencies = [
            entry for entry in resolution["dependencies"].get(plugin_id, [])
        ]
        dependents = resolution["dependents"].get(plugin_id, [])
        diagnostics = self.diagnostics.run(plugin_id, scan)
        return {
            "plugin": {
                "id": plugin_id,
                "name": (record.manifest.name if record else raw_manifest.get("name")) or plugin_id,
                "version": (record.manifest.version if record else raw_manifest.get("version")) or "",
                "status": (item or {}).get("status") or (record.status if record else "missing"),
                "error": summary.get("error", ""),
                "path": (item or {}).get("path") or (summary.get("path") or ""),
                "required": plugin_id in REQUIRED_PLUGIN_IDS,
                "loaded_at": summary.get("loaded_at", ""),
                "stale": summary.get("stale", False),
                "capabilities": (record.manifest.capabilities if record else raw_manifest.get("capabilities", [])),
                "description": (record.manifest.description if record else raw_manifest.get("description", "")),
                "author": (record.manifest.author if record else raw_manifest.get("author", "")),
                "plugin_api": (record.manifest.plugin_api if record else raw_manifest.get("plugin_api", "")),
                "api_compatibility": plugin_api_compatibility(
                    record.manifest.plugin_api if record else raw_manifest.get("plugin_api", "")
                ),
                "netlab": (record.manifest.netlab if record else raw_manifest.get("netlab", "")),
            },
            "manifest": raw_manifest,
            "dependencies": {
                "declared": dict(record.manifest.dependencies) if record else raw_manifest.get("dependencies", {}),
                "items": dependencies,
                "dependents": dependents,
                "issues": [
                    issue for issue in resolution["issues"] if issue.get("plugin_id") == plugin_id
                ],
            },
            "permissions": permissions,
            "security": summary.get("security", {}),
            "platform_security": security_capabilities(),
            "configuration": configuration,
            "runtime": {
                "status": summary.get("status", (item or {}).get("status", "")),
                "registered": summary.get("registered", {}),
                "loaded_at": summary.get("loaded_at", ""),
                "stale": summary.get("stale", False),
                "required": plugin_id in REQUIRED_PLUGIN_IDS,
            },
            "logs": self.log_store.snapshot(plugin_id),
            "diagnostics": diagnostics,
            "files": self._files(record.path if record else Path((item or {}).get("path", ""))),
        }

    @staticmethod
    def _files(root: Path) -> list[dict[str, Any]]:
        if not root or not root.is_dir():
            return []
        items: list[dict[str, Any]] = []
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            if "__pycache__" in path.parts or path.suffix in (".pyc", ".pyo"):
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            items.append(
                {"path": str(path.relative_to(root)), "bytes": stat.st_size}
            )
            if len(items) >= 500:
                break
        return items

    # ---- 生命周期 -------------------------------------------------------
    def load(self, plugin_id: str) -> dict[str, Any]:
        self.manager.scan(load=False)
        record = self.manager.get_record(plugin_id)
        if record is None:
            raise KeyError(plugin_id)
        if record.status == "loaded":
            return record.summary()
        if record.status == "disabled":
            return self.manager.set_enabled(plugin_id, True)
        if record.status in ("incompatible", "error"):
            raise ValidationError(record.error or f"插件状态为 {record.status}，无法加载")
        self._load_with_dependencies(plugin_id, set())
        record = self.manager.get_record(plugin_id)
        if record is None:
            raise KeyError(plugin_id)
        if record.status != "loaded":
            raise ValidationError(record.error or f"插件加载失败（状态 {record.status}）")
        return record.summary()

    def _load_with_dependencies(self, plugin_id: str, visiting: set[str]) -> None:
        if plugin_id in visiting:
            raise ValidationError(f"插件依赖存在环：{plugin_id}")
        visiting.add(plugin_id)
        record = self.manager.get_record(plugin_id)
        if record is None:
            raise ValidationError(f"缺少依赖插件：{plugin_id}")
        if record.status == "loaded":
            visiting.discard(plugin_id)
            return
        if record.status == "disabled":
            raise ValidationError(f"依赖插件已禁用：{plugin_id}")
        if record.status == "incompatible":
            raise ValidationError(record.error or f"依赖插件不兼容：{plugin_id}")
        for dep_id, dep_range in record.manifest.dependencies.items():
            dep = self.manager.get_record(dep_id)
            if dep is None:
                raise ValidationError(f"缺少依赖插件：{dep_id}")
            self._load_with_dependencies(dep_id, visiting)
            if dep.status != "loaded":
                raise ValidationError(f"依赖插件未加载：{dep_id}")
            from ..core.semver import satisfies

            if not satisfies(dep.manifest.version, dep_range):
                raise ValidationError(f"依赖版本不满足：{dep_id} {dep_range}")
        self.manager.load_record(plugin_id)
        visiting.discard(plugin_id)

    def unload(self, plugin_id: str) -> dict[str, Any]:
        self.manager.scan(load=False)
        record = self.manager.get_record(plugin_id)
        if record is None:
            raise KeyError(plugin_id)
        dependents = [
            item["plugin_id"]
            for item in self.scan(load=False)["plugins"]
            if item.get("plugin_id")
            and plugin_id in [dep["plugin_id"] for dep in item.get("dependencies_detail", [])]
        ]
        loaded_dependents = [
            dep
            for dep in dependents
            if (self.manager.get_record(dep) is not None and self.manager.get_record(dep).status == "loaded")
        ]
        if loaded_dependents:
            raise ValidationError("以下已加载插件依赖该插件：" + "、".join(loaded_dependents))
        return self.manager.unload(plugin_id)

    def reload(self, plugin_id: str) -> dict[str, Any]:
        self.manager.scan(load=False)
        record = self.manager.get_record(plugin_id)
        if record is None:
            raise KeyError(plugin_id)
        if record.status == "disabled":
            raise ValidationError("插件已禁用，请先启用")
        return self.manager.reload(plugin_id)

    def enable(self, plugin_id: str, enabled: bool) -> dict[str, Any]:
        self.manager.scan(load=False)
        if self.manager.get_record(plugin_id) is None:
            raise KeyError(plugin_id)
        return self.manager.set_enabled(plugin_id, enabled)

    def uninstall(self, plugin_id: str, *, cascade: bool = False) -> dict[str, Any]:
        self.manager.scan(load=False)
        record = self.manager.get_record(plugin_id)
        scan = self.scan(load=False)
        item = self._find_scanned(plugin_id, scan)
        if record is None and item is None:
            raise KeyError(plugin_id)
        if plugin_id in REQUIRED_PLUGIN_IDS:
            raise ValidationError(f"{plugin_id} 是必需插件，不能卸载")
        dependents = [
            entry["plugin_id"]
            for entry in scan["plugins"]
            if plugin_id in [dep["plugin_id"] for dep in entry.get("dependencies_detail", [])]
        ]
        removed: list[str] = []
        if dependents:
            if not cascade:
                raise ValidationError("存在依赖该插件的插件：" + "、".join(dependents) + "；请使用级联卸载")
            for dependent in dependents:
                removed.extend(self.uninstall(dependent, cascade=True)["removed"])
        path = Path(record.path) if record else Path(item["path"])
        if record is not None:
            self.manager.forget(plugin_id)
        trash = self.manager.root / ".trash"
        trash.mkdir(parents=True, exist_ok=True)
        target = trash / f"{path.name}-{time.strftime('%Y%m%d%H%M%S')}"
        shutil.move(str(path), str(target))
        removed.append(plugin_id)
        return {"removed": removed, "trash": str(target)}

    # ---- 配置 -----------------------------------------------------------
    def update_config(self, plugin_id: str, values: Any) -> dict[str, Any]:
        record = self.manager.get_record(plugin_id)
        item = self._find_scanned(plugin_id)
        if record is None and item is None:
            raise KeyError(plugin_id)
        raw = (
            record.manifest.to_payload()
            if record is not None
            else (item or {}).get("raw", {})
        )
        # to_payload 不含 configuration，从原始 manifest 文件补回。
        if "configuration" not in raw and "config_schema" not in raw:
            raw_path = Path((item or {}).get("path", "")) / "plugin.json"
            if raw_path.is_file():
                import json

                raw.update(json.loads(raw_path.read_text(encoding="utf-8")))
        schema = schema_from_manifest(raw)
        validate_schema(schema)
        return self.configuration.save(plugin_id, schema, values)

    def diagnostics_report(self, plugin_id: str | None = None) -> dict[str, Any]:
        return self.diagnostics.run(plugin_id, self.scan(load=False))


_CURRENT_PLUGIN_CENTER: contextvars.ContextVar[PluginCenterService | None] = (
    contextvars.ContextVar("netlab_plugin_center", default=None)
)
def bind_plugin_center(service: PluginCenterService) -> contextvars.Token:
    """把应用容器的插件中心绑定到当前请求/任务上下文。"""
    return _CURRENT_PLUGIN_CENTER.set(service)


def reset_plugin_center(token: contextvars.Token) -> None:
    _CURRENT_PLUGIN_CENTER.reset(token)


def get_plugin_center() -> PluginCenterService:
    """返回当前上下文的应用级插件中心；无上下文时才回退默认实例。

    插件中心服务持有 PluginManager 生命周期，不能成为跨应用共享执行状态
    的单例（A06/A07）；每个 AppContainer 在 request 上下文注入自己的实例。
    """
    current = _CURRENT_PLUGIN_CENTER.get()
    if current is None:
        raise RuntimeError(
            "插件中心未绑定应用上下文：请通过 AppContainer 创建应用，"
            "或在调用前 bind_plugin_center(service)"
        )
    return current
