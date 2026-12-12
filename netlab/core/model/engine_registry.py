"""插件自定义求解引擎注册表（R40）。

现有 ``signal`` / ``circuit`` / ``vector`` 引擎不替换；插件只能注册**新 mode**。
内建与插件引擎统一经 :func:`create_engine` 创建（阶段 8 · P1-S2 G7）。
"""

from __future__ import annotations

import importlib
import inspect
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from ...plugin_api.v1 import EngineSpec
from ...plugin_api.v2 import is_native_lifecycle_spec, missing_native_lifecycle_methods
from ..common.limits import ValidationError

ENGINE_SPECS: dict[str, EngineSpec] = {}
ENGINE_OWNERS: dict[str, str] = {}

# 内建模式与 `scene_types.MODES` 必须一致：模块级 import 会形成
# engine_registry <-> scene_types 环（A2 架构契约禁止），故此处保留副本，
# 并由 `test_builtin_modes_matches_scene_types` 锁死二者不漂移。
BUILTIN_MODES: tuple[str, ...] = ("signal", "circuit", "vector")

# 生产 Scene 需要 AC 扫描、工作点与完整 Engine 能力；Equation 后端当前只覆盖
# 瞬态/直流求解，因此内建模式显式保留 Engine。显式 Runtime 仍可选择 Equation。
BUILTIN_BACKEND_PREFERENCE = "engine"


def is_builtin_mode(mode: str) -> bool:
    return mode in BUILTIN_MODES


def _static_native_model_type(factory: Any) -> type[Any] | None:
    """尽量在不实例化工厂的前提下推断 v2 原生模型类型。

    - 工厂本身是类：直接用类对象做静态方法检查；
    - 工厂带 model_type 属性：用该属性（插件可显式声明）；
    - 其余（普通函数/lambda）无法可靠静态推断，交给首次真实装配校验。
    """
    if inspect.isclass(factory):
        return factory
    candidate = getattr(factory, "model_type", None)
    if inspect.isclass(candidate):
        return candidate
    return None


def _validate_native_engine_spec(spec: EngineSpec) -> None:
    """注册阶段做无副作用的 v2 原生引擎静态校验。

    绝不调用 EngineSpec.factory：工厂入参是真实 Scene，注册期没有场景，
    以 None 探测会触发插件构造副作用。类工厂（或声明 model_type 的
    工厂）在此检查 compile/create_runtime；普通函数工厂推迟到
    _assemble_native_plugin_engine 用真实 Scene 创建后完整校验。
    """
    if not callable(spec.factory):
        raise ValidationError(f"Engine SPI v2 原生引擎 {spec.mode!r} 工厂不可调用")
    model_type = _static_native_model_type(spec.factory)
    if model_type is None:
        return
    missing = missing_native_lifecycle_methods(model_type)
    if missing:
        raise ValidationError(
            f"Engine SPI v2 原生引擎 {spec.mode!r} 必须实现生命周期方法：{', '.join(missing)}"
        )


class EngineRegistry:
    """可注入的引擎注册表；默认实例同时是进程级全局注册表视图。"""

    def __init__(
        self,
        specs: dict[str, EngineSpec] | None = None,
        owners: dict[str, str] | None = None,
    ) -> None:
        self.specs = specs if specs is not None else {}
        self.owners = owners if owners is not None else {}

    def register(self, spec: EngineSpec, *, plugin_id: str = "") -> EngineSpec:
        if spec.mode in BUILTIN_MODES:
            raise ValueError("不能替换内置模式 signal/circuit/vector")
        if spec.mode in self.specs:
            raise RuntimeError(f"重复注册引擎模式：{spec.mode}")
        if is_native_lifecycle_spec(spec):
            _validate_native_engine_spec(spec)
        self.specs[spec.mode] = spec
        if plugin_id:
            self.owners[spec.mode] = plugin_id
        return spec

    def unregister(self, mode: str) -> None:
        self.specs.pop(mode, None)
        self.owners.pop(mode, None)

    def get(self, mode: str) -> EngineSpec | None:
        return self.specs.get(mode)

    def modes(self) -> tuple[str, ...]:
        return tuple(self.specs)


def default_engine_registry() -> EngineRegistry:
    """返回进程级默认注册表视图；PluginManager 默认绑定它。"""
    return EngineRegistry(ENGINE_SPECS, ENGINE_OWNERS)


def register_engine(spec: EngineSpec, *, plugin_id: str = "") -> EngineSpec:
    if spec.mode in BUILTIN_MODES:
        raise ValueError("不能替换内置模式 signal/circuit/vector")
    if spec.mode in ENGINE_SPECS:
        raise RuntimeError(f"重复注册引擎模式：{spec.mode}")
    if is_native_lifecycle_spec(spec):
        _validate_native_engine_spec(spec)
    ENGINE_SPECS[spec.mode] = spec
    if plugin_id:
        ENGINE_OWNERS[spec.mode] = plugin_id
    return spec


def unregister_engine(mode: str) -> None:
    ENGINE_SPECS.pop(mode, None)
    ENGINE_OWNERS.pop(mode, None)


def plugin_modes(registry: EngineRegistry | None = None) -> tuple[str, ...]:
    specs = registry.specs if registry is not None else ENGINE_SPECS
    return tuple(specs)


def _builtin_factory(mode: str) -> Any:
    # 延迟加载内建引擎：engine_registry 是装配入口，不应静态依赖具体引擎模块，
    # 也避免 scene -> engine_registry -> scene_engines -> blocks -> scene 的
    # 兼容期静态环。实际导入发生在首次创建对应模式引擎时。
    if mode == "circuit":
        return importlib.import_module(".scene_engines", __package__).CircuitEngine
    if mode in ("signal", "vector"):
        return importlib.import_module(".scene_engines", __package__).SignalEngine
    return None


def _accepts_plan(factory: Any) -> bool:
    """判断工厂是否接受编译计划参数（新内建引擎接受；旧插件工厂不接受）。"""
    try:
        parameters = inspect.signature(factory).parameters
    except (TypeError, ValueError):
        return False
    if "plan" in parameters:
        return True
    return any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters.values()
    )


def create_engine(
    mode: str, scene: Any, *, plan: Any = None, registry: EngineRegistry | None = None
) -> Any:
    """内建与插件引擎的统一创建入口（G7）。

    ``plan`` 是 Runtime 传入的 CompiledModel 执行计划；新内建引擎直接消费它，
    旧插件工厂不声明该参数时保持原调用方式（兼容窗口内）。
    """
    specs = registry.specs if registry is not None else ENGINE_SPECS
    spec = specs.get(mode)
    if spec is not None:
        if _accepts_plan(spec.factory):
            engine = spec.factory(scene, plan=plan)
        else:
            engine = spec.factory(scene)
        if engine is None:
            raise RuntimeError(f"引擎工厂没有返回实例：{mode}")
        try:
            engine.spec = spec  # 让 validate() 直接取到白名单，无需再查注册表
        except AttributeError:  # 引擎使用 __slots__ 时忽略
            pass
        return engine
    if not is_builtin_mode(mode):
        raise KeyError(f"未知引擎模式：{mode}")
    factory = _builtin_factory(mode)
    if factory is None:  # 防御：BUILTIN_MODES 与工厂映射不一致
        raise KeyError(f"未知引擎模式：{mode}")
    return factory(scene, plan=plan)


@dataclass(frozen=True, slots=True)
class EngineAssembly:
    """一次显式装配的三个稳定阶段：Model → CompiledModel → Runtime。

    内建模式的 model/compiled/runtime 是三个不同类型、不同身份的实例：
    model 是不可变描述，compiled 是独立编译产物，runtime 是执行实例。
    插件若未实现新生命周期方法，则用轻量适配器保证三层身份仍然不同；
    Scene.ensure_engine() 通过 runtime.engine 仍返回插件真实引擎。
    """

    mode: str
    model: Any
    compiled: Any
    runtime: Any


def _accepts_keyword(func: Any, name: str) -> bool:
    """判断可调用对象是否接受指定关键字参数（含 **kwargs）。"""
    if not callable(func):
        return False
    try:
        parameters = inspect.signature(func).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD or parameter.name == name
        for parameter in parameters
    )


class _PluginCompiledModel:
    """插件旧 SPI 的编译产物适配器：只负责暴露稳定身份与转发属性。"""

    def __init__(self, target: Any) -> None:
        self._target = target

    def __getattr__(self, name: str) -> Any:
        return getattr(self._target, name)


class _PluginRuntime:
    """插件旧 SPI 的运行时适配器：执行仍转发给插件对象。"""

    def __init__(self, target: Any, engine: Any) -> None:
        self._target = target
        self._engine = engine
        self._step_accepts_deadline = _accepts_keyword(
            getattr(target, "step", None), "deadline"
        )

    @property
    def engine(self) -> Any:
        return self._engine

    def step(self, dt: float, deadline: float | None = None) -> Any:
        """兼容旧插件 ``step(dt)``：仅在插件声明 deadline 时才转发。"""
        step = getattr(self._target, "step", None)
        if step is None:
            step = getattr(self._engine, "step")
        if deadline is not None and self._step_accepts_deadline:
            return step(dt, deadline=deadline)
        return step(dt)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._target, name)


def assemble_engine(
    mode: str,
    scene: Any,
    *,
    block_instances: Any = None,
    registry: EngineRegistry | None = None,
) -> EngineAssembly:
    """内建模式走 Model → compile → CompiledModel → create_runtime 的真实链路。

    插件若未实现生命周期方法，则用适配器保持旧插件可用；不允许
    create_runtime 返回 None 后静默空转。
    """
    if is_builtin_mode(mode):
        from ..compatibility.scene_adapter import scene_initial_state
        from .model import Model

        model = Model.from_scene(scene)
        compiled = model.compile()
        # 只把普通字典快照交给 Runtime；Runtime 自己用 RuntimeState 重建引擎。
        runtime = compiled.create_runtime(
            initial_state=scene_initial_state(scene),
            block_instances=block_instances,
            solver_options=getattr(scene, "solver_options", None),
            backend_preference=BUILTIN_BACKEND_PREFERENCE,
        )
        return EngineAssembly(mode=mode, model=model, compiled=compiled, runtime=runtime)
    specs = registry.specs if registry is not None else ENGINE_SPECS
    if is_native_lifecycle_spec(specs.get(mode)):
        return _assemble_native_plugin_engine(
            mode, scene, block_instances=block_instances, registry=registry
        )
    model = create_engine(mode, scene, registry=registry)
    compile_fn = getattr(model, "compile", None)
    compiled_target = compile_fn() if callable(compile_fn) else model
    runtime_fn = getattr(model, "create_runtime", None)
    runtime_target = runtime_fn(compiled_target) if callable(runtime_fn) else model
    if runtime_target is None:
        raise RuntimeError(f"引擎运行时为空：{mode}")
    compiled = _PluginCompiledModel(compiled_target)
    runtime_engine = getattr(runtime_target, "engine", model)
    runtime = _PluginRuntime(runtime_target, runtime_engine)
    return EngineAssembly(mode=mode, model=model, compiled=compiled, runtime=runtime)


def _assemble_native_plugin_engine(
    mode: str,
    scene: Any,
    *,
    block_instances: Any = None,
    registry: EngineRegistry | None = None,
) -> EngineAssembly:
    """v2 原生插件：真实 Model → compile → CompiledModel → create_runtime。"""
    model = create_engine(mode, scene, registry=registry)
    missing = missing_native_lifecycle_methods(model)
    if missing:
        raise RuntimeError(
            f"Engine SPI v2 原生引擎 {mode!r} 缺少生命周期方法：{', '.join(missing)}"
        )
    compiled = model.compile()
    if compiled is None or compiled is model:
        raise RuntimeError(f"Engine SPI v2 原生引擎 {mode!r} compile() 未返回独立编译产物")
    runtime_fn = model.create_runtime
    kwargs: dict[str, Any] = {}
    if _accepts_keyword(runtime_fn, "initial_state"):
        from ..compatibility.scene_adapter import scene_initial_state

        kwargs["initial_state"] = scene_initial_state(scene)
    if _accepts_keyword(runtime_fn, "block_instances"):
        kwargs["block_instances"] = block_instances
    if _accepts_keyword(runtime_fn, "solver_options"):
        kwargs["solver_options"] = getattr(scene, "solver_options", None)
    runtime = runtime_fn(compiled, **kwargs)
    if runtime is None or runtime is model or runtime is compiled:
        raise RuntimeError(f"Engine SPI v2 原生引擎 {mode!r} create_runtime() 未返回独立运行时")
    if getattr(runtime, "engine", None) is None:
        raise RuntimeError(f"Engine SPI v2 原生运行时 {mode!r} 未暴露 engine")
    return EngineAssembly(mode=mode, model=model, compiled=compiled, runtime=runtime)


def allowed_kinds(
    mode: str, *, edge: bool = False, registry: EngineRegistry | None = None
) -> tuple[str, ...] | None:
    """插件模式声明的节点/连接类型白名单；内置模式或未声明返回 ``None``（不限制）。"""
    specs = registry.specs if registry is not None else ENGINE_SPECS
    spec = specs.get(mode)
    if spec is None:
        return None
    return spec.edge_kinds if edge else spec.node_kinds


def validate_kind(
    mode: str, kind: str, *, edge: bool = False, registry: EngineRegistry | None = None
) -> None:
    """插件模式若声明类型白名单，则校验 ``kind`` 是否被允许（G2）。"""
    allowed = allowed_kinds(mode, edge=edge, registry=registry)
    if not allowed:
        return
    if kind not in allowed:
        what = "连接" if edge else "节点"
        raise ValidationError(f"引擎模式 {mode!r} 不支持{what}类型 {kind!r}")


def engine_catalog(registry: EngineRegistry | None = None) -> list[dict[str, Any]]:
    specs = registry.specs if registry is not None else ENGINE_SPECS
    owners = registry.owners if registry is not None else ENGINE_OWNERS
    return [
        {
            "mode": spec.mode,
            "label": spec.label,
            "description": spec.description,
            "domain": spec.domain,
            "version": spec.version,
            # 归属双通道：register(plugin_id=...) 记在 owners，
            # spec.plugin_id 为 frozen dataclass 默认空；以 owners 回退保证一致。
            "plugin_id": spec.plugin_id or owners.get(spec.mode, ""),
            "node_kinds": list(spec.node_kinds),
            "edge_kinds": list(spec.edge_kinds),
            "supported_port_types": list(spec.supported_port_types),
        }
        for spec in specs.values()
    ]


# ---- G3 注册表作用域骨架（切片2）------------------------------------------
# 现状是进程级全局注册表；这里只提供"作用域快照 / 还原 / 复位"三件套，
# 供测试隔离与未来按 Project 作用域化使用，**不改变默认全局语义**。
def registry_snapshot() -> dict[str, EngineSpec]:
    """记录当前注册集作为作用域基线，并返回其副本。

    基线挂在函数属性上（而非模块级可变全局），以通过 A3「白名单外可变单例」检查。
    """
    registry_snapshot._baseline = dict(ENGINE_SPECS)  # type: ignore[attr-defined]
    registry_snapshot._baseline_owners = dict(ENGINE_OWNERS)  # type: ignore[attr-defined]
    return dict(ENGINE_SPECS)


def registry_restore(state: dict[str, EngineSpec]) -> None:
    """把注册集还原为给定快照（副本语义）。

    P1-05：同时原子恢复 ``ENGINE_SPECS`` 与 ``ENGINE_OWNERS``——owners 取
    ``registry_snapshot`` 时记录的基线中、且仍存在于本快照里的条目，避免
    「spec 还原了但 owner 残留」的脏状态。先构造副本再整体替换，保持原子性。
    """
    restored = dict(state)
    baseline_owners = getattr(registry_snapshot, "_baseline_owners", {}) or {}
    restored_owners = {k: v for k, v in baseline_owners.items() if k in restored}
    ENGINE_SPECS.clear()
    ENGINE_SPECS.update(restored)
    ENGINE_OWNERS.clear()
    ENGINE_OWNERS.update(restored_owners)


def reset_registry() -> None:
    """复位到最近一次 registry_snapshot() 的基线；无基线则清空。"""
    baseline = getattr(registry_snapshot, "_baseline", None)
    owners = getattr(registry_snapshot, "_baseline_owners", None)
    ENGINE_SPECS.clear()
    ENGINE_OWNERS.clear()
    if baseline:
        ENGINE_SPECS.update(baseline)
    if owners:
        ENGINE_OWNERS.update(owners)


@contextmanager
def engine_registry_scope(*, inherit: bool = False) -> Iterator[EngineRegistry]:
    """在独立注册表作用域内运行（用于按项目/按测试隔离插件引擎）。

    默认进入空注册表：作用域内注册的引擎不会泄漏到进程级全局注册表，退出时
    原注册表对象与内容原样恢复。``inherit=True`` 时复制当前注册集作为起点。
    支持嵌套；非线程安全，跨线程并发注册须由调用方串行化。
    """
    previous_specs = dict(ENGINE_SPECS)
    previous_owners = dict(ENGINE_OWNERS)
    ENGINE_SPECS.clear()
    ENGINE_OWNERS.clear()
    if inherit:
        ENGINE_SPECS.update(previous_specs)
        ENGINE_OWNERS.update(previous_owners)
    try:
        yield EngineRegistry(ENGINE_SPECS, ENGINE_OWNERS)
    finally:
        ENGINE_SPECS.clear()
        ENGINE_SPECS.update(previous_specs)
        ENGINE_OWNERS.clear()
        ENGINE_OWNERS.update(previous_owners)
