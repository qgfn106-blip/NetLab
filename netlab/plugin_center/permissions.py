"""插件权限目录与声明式展示。

插件是受信任的进程内代码，permissions 只是“声明”，不是 OS 沙箱，也不阻断
插件能力；本模块只负责把声明翻译成管理页可读的授权状态与风险提示。
"""

from __future__ import annotations

from typing import Any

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


class PermissionManager:
    def describe(self, declared: list[str] | tuple[str, ...]) -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        warnings: list[str] = []
        for name in declared:
            key = str(name).strip()
            if not key:
                continue
            spec = PERMISSION_CATALOG.get(key)
            if spec is None:
                warnings.append(f"未登记的权限声明：{key}（仅声明，不做 OS 隔离）")
                spec = {
                    "risk": "unknown",
                    "granted": False,
                    "description": "未登记权限（仅声明）",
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
            "enforced": False,
            "note": "permissions 是声明式能力，不构成 OS 沙箱或强制访问控制。",
        }
