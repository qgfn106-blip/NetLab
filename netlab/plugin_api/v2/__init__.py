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
"""

from __future__ import annotations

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

PLUGIN_API_VERSION = "2.0"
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
    "PluginRuntime",
    "is_native_lifecycle_spec",
    "missing_native_lifecycle_methods",
    "version_major",
]
