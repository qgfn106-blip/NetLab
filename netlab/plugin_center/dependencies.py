"""插件依赖解析：版本范围、缺失依赖、依赖环与拓扑顺序。"""

from __future__ import annotations

from typing import Any, Iterable

from ..core.semver import satisfies

STATUS_MISSING = "missing"


def _issue(code: str, plugin_id: str, message: str, **extra: Any) -> dict[str, Any]:
    return {
        "code": code,
        "severity": "error",
        "plugin_id": plugin_id,
        "message": message,
        **extra,
    }


class DependencyResolver:
    def resolve(
        self,
        plugins: Iterable[dict[str, Any]],
        *,
        required_ids: Iterable[str] = (),
    ) -> dict[str, Any]:
        by_id: dict[str, dict[str, Any]] = {}
        duplicates: set[str] = set()
        for item in plugins:
            plugin_id = item.get("plugin_id") or item.get("id")
            if not plugin_id:
                continue
            if plugin_id in by_id:
                duplicates.add(plugin_id)
                continue
            by_id[plugin_id] = item
        issues: list[dict[str, Any]] = []
        for plugin_id in sorted(duplicates):
            issues.append(
                _issue("duplicate_id", plugin_id, f"插件 id {plugin_id!r} 在扫描结果中重复")
            )
        dependencies: dict[str, list[dict[str, Any]]] = {}
        dependents: dict[str, list[str]] = {plugin_id: [] for plugin_id in by_id}
        for plugin_id, item in by_id.items():
            manifest = item.get("manifest") or {}
            declared = manifest.get("dependencies") or {}
            entries: list[dict[str, Any]] = []
            for dep_id, dep_range in declared.items():
                dep = by_id.get(dep_id)
                version = (dep.get("manifest") or {}).get("version") if dep else None
                status = dep.get("status") if dep else STATUS_MISSING
                version_ok = False
                if dep is not None and version:
                    try:
                        version_ok = satisfies(version, dep_range)
                    except ValueError:
                        issues.append(
                            _issue(
                                "invalid_version_range",
                                plugin_id,
                                f"依赖 {dep_id} 的版本范围非法：{dep_range}",
                                dependency=dep_id,
                            )
                        )
                # 依赖可满足 = 存在 + 版本满足 + 当前可加载（disabled/加载失败/不兼容均不可用）。
                availability = status in ("loaded", "discovered")
                satisfied = bool(dep and version_ok and availability)
                entries.append(
                    {
                        "plugin_id": dep_id,
                        "range": dep_range,
                        "version": version,
                        "status": status,
                        "satisfied": satisfied,
                    }
                )
                if dep is not None:
                    dependents.setdefault(dep_id, []).append(plugin_id)
                if dep is None:
                    issues.append(
                        _issue(
                            "missing_dependency",
                            plugin_id,
                            f"缺少依赖插件 {dep_id}（要求 {dep_range}）",
                            dependency=dep_id,
                        )
                    )
                elif not version_ok:
                    if version:
                        issues.append(
                            _issue(
                                "version_conflict",
                                plugin_id,
                                f"依赖 {dep_id} 要求 {dep_range}，实际 {version}",
                                dependency=dep_id,
                            )
                        )
                elif status == "disabled":
                    issues.append(
                        _issue(
                            "dependency_disabled",
                            plugin_id,
                            f"依赖插件已禁用：{dep_id}",
                            dependency=dep_id,
                        )
                    )
                elif status == "error":
                    issues.append(
                        _issue(
                            "dependency_load_failed",
                            plugin_id,
                            f"依赖插件加载失败：{dep_id}",
                            dependency=dep_id,
                        )
                    )
                elif status == "incompatible":
                    issues.append(
                        _issue(
                            "dependency_incompatible",
                            plugin_id,
                            f"依赖插件与当前版本不兼容：{dep_id}",
                            dependency=dep_id,
                        )
                    )
                elif not availability:
                    issues.append(
                        _issue(
                            "dependency_unavailable",
                            plugin_id,
                            f"依赖插件当前不可用：{dep_id}（{status}）",
                            dependency=dep_id,
                        )
                    )
            dependencies[plugin_id] = entries
        cycle_nodes = self._detect_cycles(by_id, dependencies, issues)
        order = self._topological(by_id, dependencies, cycle_nodes)
        required_issues = [
            _issue("required_plugin_missing", plugin_id, f"缺少必需插件 {plugin_id}")
            for plugin_id in required_ids
            if plugin_id not in by_id
        ]
        return {
            "order": order,
            "issues": issues + required_issues,
            "dependencies": dependencies,
            "dependents": dependents,
            "cycles": sorted(cycle_nodes),
        }

    def _detect_cycles(
        self,
        by_id: dict[str, dict[str, Any]],
        dependencies: dict[str, list[dict[str, Any]]],
        issues: list[dict[str, Any]],
    ) -> set[str]:
        state: dict[str, int] = {}
        stack: list[str] = []
        cycle_nodes: set[str] = set()
        reported: set[tuple[str, ...]] = set()

        def visit(plugin_id: str) -> None:
            state[plugin_id] = 1
            stack.append(plugin_id)
            for entry in dependencies.get(plugin_id, []):
                dep_id = entry["plugin_id"]
                if dep_id not in by_id:
                    continue
                if state.get(dep_id, 0) == 1:
                    index = stack.index(dep_id)
                    cycle = tuple(stack[index:] + [dep_id])
                    cycle_nodes.update(cycle[:-1])
                    key = tuple(sorted(cycle))
                    if key not in reported:
                        reported.add(key)
                        issues.append(
                            _issue(
                                "cycle",
                                plugin_id,
                                "检测到循环依赖：" + " -> ".join(cycle),
                                cycle=list(cycle),
                            )
                        )
                elif state.get(dep_id, 0) == 0:
                    visit(dep_id)
            stack.pop()
            state[plugin_id] = 2

        for plugin_id in sorted(by_id):
            if state.get(plugin_id, 0) == 0:
                visit(plugin_id)
        return cycle_nodes

    @staticmethod
    def _topological(
        by_id: dict[str, dict[str, Any]],
        dependencies: dict[str, list[dict[str, Any]]],
        cycle_nodes: set[str],
    ) -> list[str]:
        state: dict[str, int] = {}
        order: list[str] = []

        def visit(plugin_id: str) -> None:
            if plugin_id in cycle_nodes or state.get(plugin_id, 0) != 0:
                return
            state[plugin_id] = 1
            for entry in dependencies.get(plugin_id, []):
                dep_id = entry["plugin_id"]
                if dep_id in by_id:
                    visit(dep_id)
            state[plugin_id] = 2
            order.append(plugin_id)

        for plugin_id in sorted(by_id):
            visit(plugin_id)
        return order

