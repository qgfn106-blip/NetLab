"""插件诊断与日志：捕获带插件 id 的日志、检查插件根目录与运行环境。"""

from __future__ import annotations

import logging
import os
import platform
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

from .. import __version__ as NETLAB_VERSION
from ..core.model.plugin_sandbox import sandbox_diagnostics
from ..core.model.plugins import LOCKFILE_NAME, PluginManager

LOG_NAME = "netlab.plugin"


class PluginLogStore(logging.Handler):
    def __init__(self, capacity: int = 500) -> None:
        super().__init__(logging.INFO)
        self.capacity = capacity
        self._records: deque[dict[str, Any]] = deque(maxlen=capacity)
        self._lock = threading.Lock()
        self._attached = False

    def install(self) -> "PluginLogStore":
        target = logging.getLogger(LOG_NAME)
        target.setLevel(logging.INFO)
        with self._lock:
            if not self._attached:
                target.addHandler(self)
                self._attached = True
        return self

    def uninstall(self) -> None:
        with self._lock:
            if self._attached:
                logging.getLogger(LOG_NAME).removeHandler(self)
                self._attached = False

    def emit(self, record: logging.LogRecord) -> None:
        try:
            name = record.name or ""
            plugin_id = name[len(LOG_NAME) + 1 :] if name.startswith(LOG_NAME + ".") else ""
            item = {
                "time": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(record.created)),
                "level": record.levelname,
                "logger": name,
                "plugin_id": plugin_id,
                "message": self.format(record),
            }
            with self._lock:
                self._records.append(item)
        except Exception:
            self.handleError(record)

    def snapshot(self, plugin_id: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._records)
        if plugin_id:
            items = [item for item in items if item["plugin_id"] == plugin_id]
        return items[-max(0, limit):]

    def clear(self) -> None:
        with self._lock:
            self._records.clear()


def _check(check_id: str, status: str, message: str, severity: str = "info", **extra: Any) -> dict[str, Any]:
    return {"id": check_id, "status": status, "severity": severity, "message": message, **extra}


class DiagnosticService:
    def __init__(
        self,
        manager: PluginManager,
        log_store: PluginLogStore,
        *,
        plugin_root: str | Path | None = None,
    ) -> None:
        self.manager = manager
        self.log_store = log_store
        self.plugin_root = Path(plugin_root or manager.root)

    def environment(self) -> dict[str, Any]:
        return {
            "netlab_version": NETLAB_VERSION,
            "python_version": sys.version.split()[0],
            "platform": platform.platform(),
            "plugin_root": str(self.plugin_root),
            "data_root": str(self.manager.data_root),
            "plugin_root_writable": os.access(self.plugin_root, os.W_OK)
            if self.plugin_root.exists()
            else False,
            "data_root_writable": os.access(self.manager.data_root, os.W_OK)
            if self.manager.data_root.exists()
            else False,
            "lockfile": str(self.manager._lock_path),
            "log_name": LOG_NAME,
        }

    def run(self, plugin_id: str | None = None, scan: dict[str, Any] | None = None) -> dict[str, Any]:
        checks: list[dict[str, Any]] = []
        env = self.environment()
        checks.append(_check("environment", "ok", "运行环境已读取", **env))
        sandbox = sandbox_diagnostics()
        checks.append(
            _check(
                "sandbox",
                "ok",
                f"进程级资源沙箱后端：{sandbox['backend']}（{sandbox['detail']}）",
                "info",
                backend=sandbox["backend"],
                limits=list(sandbox["limits"]),
            )
        )
        if not self.plugin_root.exists():
            checks.append(
                _check("plugin_root", "warning", f"插件目录不存在：{self.plugin_root}", "warning")
            )
        if scan is not None:
            for issue in scan.get("issues", []):
                checks.append(
                    _check(
                        "scan:" + str(issue.get("code", "issue")),
                        "error" if issue.get("severity") == "error" else "warning",
                        str(issue.get("message", "")),
                        str(issue.get("severity", "error")),
                        plugin_id=issue.get("plugin_id") or "",
                    )
                )
        records = getattr(self.manager, "_records", {})
        if plugin_id:
            record = records.get(plugin_id)
            if record is None:
                checks.append(_check("plugin", "error", f"插件不存在：{plugin_id}"))
            else:
                checks.append(
                    _check(
                        "plugin",
                        "ok" if record.status == "loaded" else "warning",
                        f"插件状态：{record.status}",
                        "error" if record.status == "error" else "info",
                        plugin_id=plugin_id,
                    )
                )
                if record.status == "error" and record.error:
                    checks.append(_check("plugin_error", "error", record.error, "error", plugin_id=plugin_id))
                manifest_file = record.path / "plugin.json"
                checks.append(
                    _check(
                        "manifest_file",
                        "ok" if manifest_file.is_file() else "error",
                        "plugin.json " + ("存在" if manifest_file.is_file() else "缺失"),
                        plugin_id=plugin_id,
                    )
                )
                entry_module = record.manifest.entry.split(":", 1)[0].replace(".", "/")
                candidates = [
                    record.path / f"{entry_module}.py",
                    record.path / entry_module / "__init__.py",
                ]
                checks.append(
                    _check(
                        "entry_file",
                        "ok" if any(path.is_file() for path in candidates) else "error",
                        "入口模块" + ("存在" if any(path.is_file() for path in candidates) else "缺失"),
                        plugin_id=plugin_id,
                    )
                )
        else:
            loaded = sum(1 for record in records.values() if record.status == "loaded")
            errors = [record for record in records.values() if record.status == "error"]
            checks.append(
                _check("plugins", "ok" if not errors else "warning", f"已记录 {len(records)} 个插件，已加载 {loaded} 个")
            )
            for record in errors:
                checks.append(
                    _check(
                        "plugin_error:" + record.manifest.id,
                        "error",
                        record.error or "插件处于 error 状态",
                        "error",
                        plugin_id=record.manifest.id,
                    )
                )
        lock_path = Path(env["lockfile"])
        if lock_path.exists():
            checks.append(_check("lockfile", "ok", f"状态文件存在：{lock_path}"))
        else:
            checks.append(_check("lockfile", "info", "状态文件尚未创建（首次加载插件时生成）"))
        counts = {"error": 0, "warning": 0, "info": 0}
        for check in checks:
            counts[check["status"]] = counts.get(check["status"], 0) + 1
        return {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "environment": env,
            "checks": checks,
            "summary": {
                "ok": counts.get("ok", 0),
                "warning": counts.get("warning", 0),
                "error": counts.get("error", 0),
                "info": counts.get("info", 0),
            },
        }
