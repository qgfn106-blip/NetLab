"""Netlab plugin API v2：插件引擎 native-lifecycle 契约。

v2 是 v1 的加性扩展：EngineSpec、声明式 spec 和 v1 导入路径保持兼容；
插件继续用 v1 的 EngineSpec 注册声明。

启用原生三层生命周期的唯一开关是 EngineSpec.version 的主版本号：
- 主版本 < 2（含空字符串）：走 v1 兼容适配器
  （_PluginCompiledModel / _PluginRuntime）；
- 主版本 >= 2：声明插件自己实现真实的 Model → compile → CompiledModel →
  create_runtime 链路，注册表在注册时校验生产对象具备 compile /
  create_runtime，装配时不再包适配器。

原生插件契约（均为鸭子类型，不要求继承内部类）：
- PluginModel：compile() -> PluginCompiledModel、
  create_runtime(compiled, *, initial_state=None, block_instances=None,
  solver_options=None) -> PluginRuntime；
- PluginCompiledModel：独立编译产物（只需不是 model 本身，通常持有 mode）；
- PluginRuntime：暴露 engine、scene、step(dt, *, deadline=None)、
  snapshot/restore、dispose，并提供 Scene.step/reset/zero_time 所需的
  stats()/reset()/zero_time()/probes()；Scene.ensure_engine 通过
  runtime.engine 继续拿到底层引擎。

本模块只定义契约和判定工具，不导入 netlab.core 的注册表，避免反向依赖。

v2 另外提供声明式注册协议（Domain/Component/PortType/EquationProvider/
Solver）：插件通过 PluginContextV2 注册，宿主 PluginManager 按能力装入
对应注册表。这些注册是加性的，不改变内置引擎的编译与执行路径。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from ..v1 import (  # noqa: F401  (re-export v1 stable facade)
    AnalysisContext,
    AnalysisResult,
    AnalysisSpec,
    CompiledModel,
    ComputeSpec,
    DataFormatSpec,
    Diagnostic,
    ElementSpec,
    EngineProtocol,
    EngineSpec,
    MethodSpec,
    PanelSpec,
    ParamSpec,
    PluginContext,
    RuntimeSnapshot,
    TemplateSpec,
    VisualSpec,
)


@dataclass(frozen=True)
class DomainSpec:
    """插件声明的领域（domain）描述。"""

    id: str
    label: str
    description: str = ""
    quantities: tuple[str, ...] = ()
    version: str = "1.0"


@dataclass(frozen=True)
class PortTypeSpec:
    """插件声明的端口类型；type 对应 v1 PortDesc 的 type，physical_quantity 对应 PortDesc.quantity。"""

    name: str
    label: str
    domain: str = ""
    unit: str = ""
    dimension: str = ""
    description: str = ""
    physical_quantity: str = ""


@dataclass(frozen=True)
class ComponentSpec:
    """插件声明的组件类型（节点/元件）及其端口与方程提供者绑定。"""

    kind: str
    label: str
    domain: str
    description: str = ""
    params: tuple[Any, ...] = ()
    ports: tuple[Any, ...] = ()
    equation_provider: str = ""


@dataclass(frozen=True)
class EquationProviderSpec:
    """插件声明的方程提供者；factory 可选，须返回实现 EquationProvider Protocol 的对象，None 表示仅声明元数据。"""

    name: str
    label: str
    description: str = ""
    modes: tuple[str, ...] = ()
    factory: Any = None
    version: str = "1.0"


@dataclass(frozen=True)
class SolverSpec:
    """插件声明的数值求解器；factory 可选，须返回求解后端对象，None 表示仅声明元数据。"""

    kind: str
    label: str
    description: str = ""
    factory: Any = None
    linear: bool = True


from .._version import PLUGIN_API_VERSION_V2 as PLUGIN_API_VERSION
NATIVE_LIFECYCLE_MIN_MAJOR = 2


def version_major(value: Any) -> int | None:
    """返回 EngineSpec.version 的主版本号；不可解析返回 None。"""
    text = str(value or "").strip()
    if not text:
        return None
    head = text.split(".", 1)[0]
    try:
        return int(head)
    except (TypeError, ValueError):
        return None


def is_native_lifecycle_spec(spec: Any) -> bool:
    """判断一个 EngineSpec 是否按 v2 原生生命周期声明。"""
    major = version_major(getattr(spec, "version", ""))
    return major is not None and major >= NATIVE_LIFECYCLE_MIN_MAJOR


def missing_native_lifecycle_methods(model: Any) -> tuple[str, ...]:
    """返回原生引擎模型缺少的必需方法名；空元组代表契约完整。"""
    missing: list[str] = []
    if not callable(getattr(model, "compile", None)):
        missing.append("compile")
    if not callable(getattr(model, "create_runtime", None)):
        missing.append("create_runtime")
    return tuple(missing)


@runtime_checkable
class PluginCompiledModel(Protocol):
    """插件原生编译产物；必须与 PluginModel 身份不同。"""

    mode: str


@runtime_checkable
class PluginRuntime(Protocol):
    """插件原生运行实例；必须与 model / compiled 身份不同。"""

    engine: Any
    scene: Any

    def step(self, dt: float, *, deadline: float | None = None) -> Any: ...
    def stats(self) -> dict[str, Any]: ...
    def reset(self) -> None: ...
    def zero_time(self) -> None: ...
    def probes(self) -> dict[str, Any]: ...
    def snapshot(self) -> Any: ...
    def restore(self, snapshot: Any) -> None: ...
    def dispose(self) -> None: ...


class PluginContextV2(PluginContext):
    """plugin_api 2.0 的插件上下文：在 v1 基础上增加声明式注册协议。

    这些注册只进入宿主注册表，不改变内置 signal/circuit/vector 引擎；
    ComponentSpec 也不会自动进入 CompiledModel 的解析路径（P4 只交付
    注册协议与外部插件接入示例）。
    """

    def register_domain(self, spec: DomainSpec) -> None:
        self._register("domain", spec)

    def register_component(self, spec: ComponentSpec) -> None:
        self._register("component", spec)

    def register_port_type(self, spec: PortTypeSpec) -> None:
        self._register("port_type", spec)

    def register_equation_provider(self, spec: EquationProviderSpec) -> None:
        self._register("equation_provider", spec)

    def register_solver(self, spec: SolverSpec) -> None:
        self._register("solver", spec)


@runtime_checkable
class PluginModel(Protocol):
    """插件原生模型对象：负责编译和创建独立运行实例。"""

    def compile(self) -> PluginCompiledModel: ...
    def create_runtime(
        self,
        compiled: PluginCompiledModel,
        *,
        initial_state: Any = None,
        block_instances: Any = None,
        solver_options: Any = None,
    ) -> PluginRuntime: ...


__all__ = [
    "PLUGIN_API_VERSION",
    "NATIVE_LIFECYCLE_MIN_MAJOR",
    "RuntimeSnapshot",
    "CompiledModel",
    "Diagnostic",
    "AnalysisContext",
    "AnalysisResult",
    "AnalysisSpec",
    "ComputeSpec",
    "DataFormatSpec",
    "EngineProtocol",
    "EngineSpec",
    "ElementSpec",
    "MethodSpec",
    "PanelSpec",
    "ParamSpec",
    "PluginContext",
    "TemplateSpec",
    "VisualSpec",
    "PluginCompiledModel",
    "PluginModel",
    "PluginContextV2",
    "DomainSpec",
    "PortTypeSpec",
    "ComponentSpec",
    "EquationProviderSpec",
    "SolverSpec",
    "PluginRuntime",
    "is_native_lifecycle_spec",
    "missing_native_lifecycle_methods",
    "version_major",
]
