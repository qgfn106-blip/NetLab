"""PluginFacade 的具体实现：插件与平台之间的受控读写边界。

CORE_INTERFACE_CONTRACTS.md 定义的 PluginFacade Protocol 只有声明；本模块给出
可执行版本。它的职责不是沙箱（插件仍是受信任的进程内代码），而是：

- 注册只能进入暂存区（由 PluginManager 原子落表），且能力必须已在 manifest 声明；
- 读模型只返回编译摘要，绝不泄露 Runtime 状态；
- 写参数只允许白名单内的可写参数，其余一律拒绝。
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any

from ..core.common.limits import ValidationError


class PluginFacadeError(RuntimeError):
    """门面调用不满足约束时抛出。"""


class PluginFacade:
    """受控插件门面（不替代 OS 沙箱，只限制门面 API 的权限边界）。"""

    def __init__(
        self,
        plugin_id: str,
        capabilities: Iterable[str],
        *,
        sink: Callable[[str, Any], None] | None = None,
        compiled: Any = None,
        probes: Mapping[str, float] | None = None,
        parameters: Mapping[str, float] | None = None,
        writable_parameters: Iterable[str] = (),
        parameter_writer: Callable[[str, float], None] | None = None,
    ) -> None:
        self.plugin_id = plugin_id
        self.capabilities = frozenset(map(str, capabilities))
        self._sink = sink
        self._compiled = compiled
        self._probes = dict(probes or {})
        self._parameters = dict(parameters or {})
        self._writable = frozenset(map(str, writable_parameters))
        self._parameter_writer = parameter_writer
        self.registrations: list[tuple[str, Any]] = []
        self.port_types: dict[str, Any] = {}

    # ---- 注册：暂存 + 能力声明校验 -------------------------------------
    def _stage(self, capability: str, spec: Any) -> Any:
        if capability not in self.capabilities:
            raise PluginFacadeError(
                f"插件 {self.plugin_id!r} 未在 manifest 声明能力 {capability!r}"
            )
        self.registrations.append((capability, spec))
        if self._sink is not None:
            self._sink(capability, spec)
        return spec

    def register(self, capability: str, spec: Any) -> Any:
        """通用注册入口：先校验能力声明，再进入暂存区。"""
        return self._stage(capability, spec)

    def register_compute(self, spec: Any) -> Any:
        return self._stage("compute", spec)

    def register_method(self, spec: Any) -> Any:
        return self._stage("method", spec)

    def register_element(self, spec: Any) -> Any:
        return self._stage("element", spec)

    def register_port_type(self, port_type: Any) -> None:
        key = getattr(port_type, "name", None) or str(port_type)
        self.port_types[str(key)] = port_type
        self._stage("port_type", port_type)

    def register_domain(self, spec: Any) -> None:
        self._stage("domain", spec)

    def register_component(self, spec: Any) -> None:
        self._stage("component", spec)

    def register_equation_provider(self, spec: Any) -> None:
        self._stage("equation_provider", spec)

    def register_solver(self, spec: Any) -> None:
        self._stage("solver", spec)

    def register_node_kind(self, kind: str, spec: Mapping[str, Any]) -> None:
        self._stage("element", {"kind": kind, "spec": dict(spec)})

    def register_edge_kind(self, kind: str, spec: Mapping[str, Any]) -> None:
        self._stage("element", {"kind": kind, "spec": dict(spec)})

    def register_analysis_spec(self, spec: Any) -> None:
        self._stage("analysis", spec)

    def register_data_format(self, spec: Any) -> None:
        self._stage("data_io", spec)

    def register_panel(self, spec: Any) -> None:
        self._stage("panel", spec)

    def register_visual(self, spec: Any) -> None:
        self._stage("visual", spec)

    def register_template(self, spec: Any) -> None:
        self._stage("template", spec)

    def register_engine_spec(self, spec: Any) -> None:
        self._stage("engine", spec)

    # ---- 只读编译摘要 ---------------------------------------------------
    def read_compiled_summary(self) -> Mapping[str, Any]:
        compiled = self._compiled
        if compiled is None:
            raise PluginFacadeError(f"插件 {self.plugin_id!r} 尚无可用编译产物")
        if isinstance(compiled, Mapping):
            get = compiled.get
            order = get("order") or ()
            components = get("components") or ()
            equation = get("equation_structure") or {}
        else:
            def get(name: str, default: Any = None) -> Any:
                return getattr(compiled, name, default)
            order = get("order", ()) or ()
            components = get("components", ()) or ()
            equation = get("equation_structure", {}) or {}
        variables = equation.get("variable_count", 0) if isinstance(equation, Mapping) else 0
        return {
            "mode": get("mode", ""),
            "integration": get("integration", ""),
            "solve_algebraic": bool(get("solve_algebraic", False)),
            "order": list(order),
            "node_count": len(get("nodes", ()) or ()),
            "edge_count": len(get("edges", ()) or ()),
            "component_count": len(components),
            "variable_count": int(variables),
            "fingerprint": get("fingerprint", ""),
            "model_fingerprint": get("model_fingerprint", ""),
        }

    # ---- 探针与参数 -----------------------------------------------------
    def read_probe(self, name: str) -> float:
        if name not in self._probes:
            raise PluginFacadeError(f"探针 {name!r} 不存在")
        return float(self._probes[name])

    def read_parameter(self, name: str) -> float:
        if name not in self._parameters:
            raise PluginFacadeError(f"参数 {name!r} 不存在")
        return float(self._parameters[name])

    def write_parameter(self, name: str, value: float) -> None:
        if name not in self._writable:
            raise ValidationError(f"参数 {name!r} 不在可写白名单")
        if self._parameter_writer is not None:
            self._parameter_writer(name, float(value))
        else:
            self._parameters[name] = float(value)

    def snapshot_parameters(self) -> dict[str, float]:
        return dict(self._parameters)


__all__ = ["PluginFacade", "PluginFacadeError"]