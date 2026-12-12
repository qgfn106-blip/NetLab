"""Netlab plugin API v1（稳定门面）。

插件作者只应从这个包导入；不要直接依赖 ``netlab.core`` 内部模块。平台会把
这里的声明适配到内部注册表，并保持 ``NodeRecord`` / ``EdgeRecord`` 结构不变。

扩展边界（契约）：
- **引擎 mode ≠ 功能块 mode**。插件可经 ``EngineSpec`` + ``register_engine`` 注册
  自定义**求解引擎 mode**（不能替换内置 ``signal`` / ``circuit`` / ``vector``）；
  但 ``BlockDef.mode``（功能块自定义模式）当前**仅允许** ``signal`` / ``vector`` /
  ``circuit``，不支持插件新增功能块 mode。
- 若需插件自定义功能块模式，属 Plugin API V2 范畴，须另行定义 Typed Port、
  生命周期、持久化、权限边界与兼容性，不在 v1 契约内。
- 本 API 是**进程内 Python 扩展接口，不是操作系统级安全沙箱**；插件在宿主进程内
  运行、拥有与宿主相同能力，不要依赖它做不可信代码隔离。需要资源隔离的
  重计算/辅助代码可调用 ``ctx.run_sandboxed(...)``，它在独立进程中执行并施加
  平台可用的内存/CPU/子进程限制（资源隔离，不是文件/网络强制隔离）。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Protocol, runtime_checkable

# ParamSpec 是平台与插件共享的参数模式。它是稳定门面的一部分。
from ...core.compute.params import ParamSpec  # noqa: F401

from .._version import PLUGIN_API_VERSION_V1 as PLUGIN_API_VERSION
from .._version import PLUGIN_SCHEMA
KIND_PREFIX = "plugin."


@dataclass(frozen=True)
class ComputeSpec:
    """一个信号/向量节点的计算方式。factory(params) 返回 handler(ctx)。"""

    kind: str
    label: str
    group: str
    description: str
    params: tuple[ParamSpec, ...]
    factory: Callable[[dict[str, Any]], Callable[[Any], dict[str, Any]] | None]
    outputs: tuple[str, ...] = ()
    notes: str = ""
    formula: str = ""


@dataclass(frozen=True)
class MethodSpec:
    """一条连接的传递函数；factory(params) 返回 transfer(source,target,...)。"""

    kind: str
    label: str
    group: str
    description: str
    params: tuple[ParamSpec, ...]
    factory: Callable[[dict[str, Any]], Callable[..., dict[str, Any]]]
    outputs: tuple[str, ...] = ()
    notes: str = ""
    formula: str = ""


@dataclass(frozen=True)
class ElementSpec:
    """一个电路元件；element_cls 必须是平台的 CircuitElement 子类。"""

    kind: str
    label: str
    description: str
    params: tuple[ParamSpec, ...]
    element_cls: type[Any]
    notes: str = ""
    group: str = "插件"
    formula: str = ""
    pins: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class AnalysisSpec:
    kind: str
    label: str
    description: str
    params: tuple[ParamSpec, ...]
    modes: tuple[str, ...]
    run: Callable[["AnalysisContext"], "AnalysisResult"]


@dataclass
class AnalysisContext:
    scene: Any
    simulation: Any | None
    params: dict[str, Any]
    probes: list[str] = field(default_factory=list)
    input_node: str | None = None
    output_node: str | None = None
    logger: logging.Logger = field(
        default_factory=lambda: logging.getLogger("netlab.plugin")
    )


@dataclass
class AnalysisResult:
    kind: str = "summary"
    series: list[dict[str, Any]] = field(default_factory=list)
    table: list[dict[str, Any]] | None = None
    summary: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class DataFormatSpec:
    kind: str
    label: str
    extensions: tuple[str, ...]
    mime_types: tuple[str, ...]
    read: Callable[[bytes, dict[str, Any]], dict[str, Any]]
    write: Callable[[dict[str, Any], dict[str, Any]], bytes]


@dataclass(frozen=True)
class PanelSpec:
    id: str
    title: str
    slot: str = "right"
    layout: dict[str, Any] = field(default_factory=dict)
    data_sources: tuple[str, ...] = ("recorder",)


@dataclass(frozen=True)
class VisualSpec:
    kind: str
    label: str
    icon: str = ""
    accent: str = ""
    fields: tuple[str, ...] = ()


@dataclass(frozen=True)
class TemplateSpec:
    """一个场景模板生成器；builder(params) 返回 scene payload。"""

    kind: str
    label: str
    description: str
    builder: Callable[[dict[str, Any]], dict[str, Any]]


@dataclass(frozen=True)
class EngineSpec:
    mode: str
    label: str
    description: str
    factory: Callable[[Any], Any]
    node_kinds: tuple[str, ...] = ()
    edge_kinds: tuple[str, ...] = ()
    # ---- Engine SPI v2（G1）：加性字段，带默认值，旧构造不变 ----
    domain: str = ""
    version: str = ""
    supported_port_types: tuple[str, ...] = ()
    plugin_id: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    # REM-B2-02 (PS-02)：engine 插件注册键；为空则按 mode 派生（须与 mode 一致）。
    kind: str = ""


@dataclass(frozen=True)
class Diagnostic:
    """能力校验诊断（Engine SPI v2 · 切片2 骨架）。"""

    severity: str
    code: str
    message: str
    item: str = ""


@dataclass(frozen=True)
class CompiledModel:
    """编译产物骨架：当前仅持有引擎引用，不承载数值内核（Proposed 契约）。"""

    mode: str
    engine: Any


@dataclass(frozen=True)
class RuntimeSnapshot:
    """插件可见的运行快照：与核心 RuntimeSnapshot 使用同一字段契约。"""

    mode: str
    state: dict[str, Any]
    scene_fingerprint: str = ""
    version: str = "plugin-runtime-snapshot/1.0"
    model_fingerprint: str = ""
    compiled_fingerprint: str = ""
    generation: int = 0
    checksum: str = ""

    def __post_init__(self) -> None:
        if not self.checksum:
            object.__setattr__(self, "checksum", self.calculated_checksum())

    def calculated_checksum(self) -> str:
        import hashlib
        import json

        payload = {
            "version": self.version,
            "mode": self.mode,
            "model_fingerprint": self.model_fingerprint,
            "compiled_fingerprint": self.compiled_fingerprint,
            "generation": self.generation,
            "state": self.state,
            "scene_fingerprint": self.scene_fingerprint,
        }
        raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def to_payload(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "mode": self.mode,
            "model_fingerprint": self.model_fingerprint,
            "compiled_fingerprint": self.compiled_fingerprint,
            "generation": self.generation,
            "state": self.state,
            "scene_fingerprint": self.scene_fingerprint,
            "checksum": self.checksum,
        }


@runtime_checkable
class EngineProtocol(Protocol):
    def build(self, scene: Any, store: Any) -> None: ...
    def step(self, dt: float) -> None: ...
    def reset(self) -> None: ...
    def probes(self) -> dict[str, Any]: ...
    def stats(self) -> dict[str, Any]: ...


class PluginContext:
    """插件入口函数收到的上下文。

    ``register_*`` 只登记声明；真正写入平台注册表由 PluginManager 统一完成，
    因此插件不能绕过能力声明，也不会在异常时留下半注册状态。
    """

    def __init__(
        self,
        plugin_id: str,
        plugin_dir: Path,
        data_dir: Path,
        *,
        manifest: Any = None,
        logger: logging.Logger | None = None,
        sink: Callable[[str, Any], None] | None = None,
        facade: Any = None,
    ) -> None:
        self.plugin_id = plugin_id
        self.plugin_dir = Path(plugin_dir)
        self.data_dir = Path(data_dir)
        self.manifest = manifest
        self.logger = logger or logging.getLogger(f"netlab.plugin.{plugin_id}")
        self._sink = sink
        self.facade = facade
        self.registrations: list[tuple[str, Any]] = []

    def data_path(self, relative: str) -> Path:
        """解析插件自己的 data_dir 内路径；拒绝绝对路径与“..”逃逸。"""
        candidate = Path(relative)
        if candidate.is_absolute():
            raise ValueError("插件数据路径必须是相对路径")
        root = self.data_dir.resolve()
        target = (self.data_dir / candidate).resolve()
        if target != root and root not in target.parents:
            raise ValueError("插件数据路径越界")
        return target

    def _register(self, capability: str, spec: Any) -> Any:
        if self.facade is not None:
            # 能力声明校验在门面内完成，注册项由门面的 sink 回写 registrations。
            return self.facade.register(capability, spec)
        self.registrations.append((capability, spec))
        if self._sink is not None:
            self._sink(capability, spec)
        return spec

    def register_compute(self, spec: ComputeSpec) -> ComputeSpec:
        return self._register("compute", spec)

    def register_method(self, spec: MethodSpec) -> MethodSpec:
        return self._register("method", spec)

    def register_element(self, spec: ElementSpec) -> ElementSpec:
        return self._register("element", spec)

    def register_analysis(self, spec: AnalysisSpec) -> AnalysisSpec:
        return self._register("analysis", spec)

    def register_data_format(self, spec: DataFormatSpec) -> DataFormatSpec:
        return self._register("data_io", spec)

    def register_panel(self, spec: PanelSpec) -> PanelSpec:
        return self._register("panel", spec)

    def register_visual(self, spec: VisualSpec) -> VisualSpec:
        return self._register("visual", spec)

    def register_engine(self, spec: EngineSpec) -> EngineSpec:
        return self._register("engine", spec)

    def register_template(self, spec: TemplateSpec) -> TemplateSpec:
        return self._register("template", spec)

    def run_sandboxed(
        self,
        source: str,
        *,
        timeout_s: float = 5.0,
        memory_mb: int = 256,
        cpu_seconds: int = 5,
        max_processes: int = 1,
        max_open_files: int = 64,
    ) -> Any:
        """在独立进程中执行一段 Python 源码，返回 SandboxResult。

        工作目录为插件 data_dir，sys.path 前置插件目录；这是资源隔离，
        不是文件系统/网络的强制访问控制。超时或超限时子进程被终止。
        """
        from ...plugins.sandbox import SandboxLimits, run_python_sandboxed

        self.data_dir.mkdir(parents=True, exist_ok=True)
        return run_python_sandboxed(
            source,
            cwd=self.data_dir,
            sys_path=(str(self.plugin_dir),),
            limits=SandboxLimits(
                timeout_s=timeout_s,
                memory_mb=memory_mb,
                cpu_seconds=cpu_seconds,
                max_processes=max_processes,
                max_open_files=max_open_files,
            ),
        )


__all__ = [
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
    "KIND_PREFIX",
    "MethodSpec",
    "PLUGIN_API_VERSION",
    "PLUGIN_SCHEMA",
    "PanelSpec",
    "ParamSpec",
    "PluginContext",
    "TemplateSpec",
    "VisualSpec",
]
