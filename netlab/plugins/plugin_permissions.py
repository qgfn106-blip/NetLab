"""插件权限目录与 manifest 级权限闸门。

本模块在加载插件前拒绝未授权/未登记的权限声明，避免 manifest 悄悄申请高风险能力。
运行时另有 netlab.plugins.security 的审计守卫，拦截未授权的文件/网络/子进程/ctypes 调用；
资源用量由 plugin_sandbox 的独立进程限制（资源约束，不是 OS 级强制访问控制）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

PERMISSION_CATALOG: dict[str, dict[str, Any]] = {
    "filesystem:plugin_data": {
        "risk": "low",
        "granted": True,
        "description": "读写插件自己的 data_dir（推荐）",
    },
    "filesystem:read": {
        "risk": "high",
        "granted": False,
        "description": "读取插件目录之外的宿主文件（未授予）",
    },
    "filesystem:write": {
        "risk": "high",
        "granted": False,
        "description": "写入插件目录之外的宿主文件（未授予）",
    },
    "network:none": {
        "risk": "none",
        "granted": True,
        "description": "显式声明不使用网络",
    },
    "network:outbound": {
        "risk": "high",
        "granted": False,
        "description": "发起网络请求（未授予）",
    },
    "subprocess:none": {
        "risk": "none",
        "granted": True,
        "description": "显式声明不启动子进程",
    },
    "subprocess:spawn": {
        "risk": "high",
        "granted": False,
        "description": "启动子进程（未授予）",
    },
    "clipboard:read": {"risk": "medium", "granted": False, "description": "读取剪贴板"},
    "clipboard:write": {"risk": "medium", "granted": False, "description": "写入剪贴板"},
    "recorder": {"risk": "medium", "granted": True, "description": "录制仿真数据到分析工作台"},
    "analysis": {"risk": "low", "granted": True, "description": "向分析工作台提供分析能力"},
}


class PluginPermissionError(ValueError):
    """manifest 声明了未授权或未登记的权限。"""


@dataclass(frozen=True)
class PermissionReport:
    declared: tuple[str, ...]
    allowed: tuple[str, ...]
    denied: tuple[str, ...]
    unknown: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.denied and not self.unknown


class PermissionPolicy:
    """按目录判定权限；默认目录为内置目录，可注入测试目录。"""

    def __init__(self, catalog: dict[str, dict[str, Any]] | None = None) -> None:
        self.catalog = dict(catalog or PERMISSION_CATALOG)

    def _keys(self, declared: Iterable[str]) -> tuple[str, ...]:
        keys: list[str] = []
        for item in declared:
            key = str(item).strip()
            if key and key not in keys:
                keys.append(key)
        return tuple(keys)

    def check(self, declared: Iterable[str]) -> PermissionReport:
        keys = self._keys(declared)
        denied = tuple(
            key
            for key in keys
            if key in self.catalog and not self.catalog[key].get("granted", False)
        )
        unknown = tuple(key for key in keys if key not in self.catalog)
        allowed = tuple(
            key
            for key in keys
            if key in self.catalog and self.catalog[key].get("granted", False)
        )
        return PermissionReport(
            declared=keys, allowed=allowed, denied=denied, unknown=unknown
        )

    def validate(self, declared: Iterable[str]) -> PermissionReport:
        report = self.check(declared)
        if report.ok:
            return report
        parts: list[str] = []
        if report.denied:
            parts.append("未授权：" + ", ".join(report.denied))
        if report.unknown:
            parts.append("未登记：" + ", ".join(report.unknown))
        raise PluginPermissionError("插件权限声明被拒绝（" + "；".join(parts) + "）")

    def describe(self, declared: Iterable[str]) -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        warnings: list[str] = []
        for key in self._keys(declared):
            spec = self.catalog.get(key)
            if spec is None:
                warnings.append(f"未登记的权限声明：{key}")
                spec = {
                    "risk": "unknown",
                    "granted": False,
                    "description": "未登记权限（加载时拒绝）",
                }
            items.append({"name": key, **spec})
        return {
            "declared": [item["name"] for item in items],
            "items": items,
            "warnings": warnings,
            "summary": {
                "total": len(items),
                "granted": sum(1 for item in items if item["granted"]),
                "requires_review": sum(1 for item in items if not item["granted"]),
            },
            "enforced": True,
            "mode": "manifest+runtime-audit",
            "note": "加载前拒绝未授权/未登记权限；运行时审计守卫拦截未授权的文件/网络/子进程/ctypes 调用；资源用量由独立进程沙箱限制（非 OS 强制访问控制）。",
        }