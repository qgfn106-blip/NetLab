"""Compute Backend 装配：把 EngineRegistry 引擎适配为 Runtime 的正式后端。

Runtime 只依赖 :class:`netlab.core.contracts.compute.ComputeBackend` 协议；
引擎工厂的查找与创建集中在本模块，Runtime 不再动态导入
`core.model.engine_registry`，也不再把 Scene 当作运行态权威。
"""

from __future__ import annotations

import importlib
from typing import Any, Mapping


class EngineComputeBackend:
    """把既有 Engine 对象适配为 ComputeBackend 协议。

    适配器只负责转发生命周期与执行调用；数值算法仍由各领域 Engine 实现，
    不把电路 MNA/Newton/稀疏求解等替换成通用求解器。
    """

    name = "engine-compute-backend"

    def __init__(self, engine: Any) -> None:
        self._engine = engine

    @property
    def engine(self) -> Any:
        """底层引擎，仅供兼容属性与调试读取。"""
        return self._engine

    def initialize(self, compiled: Any = None) -> None:
        initializer = getattr(self._engine, "initialize", None)
        if callable(initializer):
            initializer()
            return
        reset = getattr(self._engine, "reset", None)
        if callable(reset):
            reset()

    def step(self, dt: float, **kwargs: Any) -> Mapping[str, Any]:
        step = getattr(self._engine, "step", None)
        if not callable(step):
            raise TypeError(f"引擎 {type(self._engine).__name__} 不支持 step()")
        result = step(dt, **kwargs)
        return result if isinstance(result, Mapping) else {}

    def solve(self) -> Mapping[str, Any]:
        solve = getattr(self._engine, "solve", None)
        if not callable(solve):
            return {}
        result = solve()
        return result if isinstance(result, Mapping) else {}

    def diagnostics(self) -> Mapping[str, Any]:
        diagnostics = getattr(self._engine, "diagnostics", None)
        if not callable(diagnostics):
            return {}
        result = diagnostics()
        return result if isinstance(result, Mapping) else {}

    def capture_checkpoint(self) -> Mapping[str, Any]:
        capture = getattr(self._engine, "capture_checkpoint", None)
        if not callable(capture):
            return {}
        result = capture()
        return result if isinstance(result, Mapping) else {}

    def restore_checkpoint(self, payload: Mapping[str, Any]) -> None:
        restore = getattr(self._engine, "restore_checkpoint", None)
        if callable(restore):
            restore(payload)

    def reset(self) -> None:
        reset = getattr(self._engine, "reset", None)
        if callable(reset):
            reset()

    def zero_time(self) -> None:
        zero = getattr(self._engine, "zero_time", None)
        if callable(zero):
            zero()

    def dispose(self) -> None:
        dispose = getattr(self._engine, "dispose", None)
        if callable(dispose):
            dispose()


_EQUATION_SIGNAL_NODE_KINDS = frozenset({"manual", "source", "sum", "gain"})
_EQUATION_CIRCUIT_EDGE_KINDS = frozenset(
    {"resistor", "capacitor", "inductor", "vsource", "isource"}
)


def _equation_backend_supported(plan: Any) -> bool:
    """只对 Equation IR 能忠实表达的模型启用方程后端，其余交专业引擎。"""
    if plan is None or getattr(plan, "equation_status", "") != "compiled":
        return False
    mode = str(getattr(plan, "mode", ""))
    if mode == "signal":
        return all(
            str(getattr(node, "kind", "")) in _EQUATION_SIGNAL_NODE_KINDS
            for node in getattr(plan, "nodes", ())
        )
    if mode == "circuit":
        return all(
            str(getattr(edge, "kind", "")).lower() in _EQUATION_CIRCUIT_EDGE_KINDS
            for edge in getattr(plan, "edges", ())
            if getattr(edge, "enabled", True)
        )
    return False


def create_compute_backend(
    mode: str,
    state: Any,
    *,
    plan: Any = None,
    registry: Any = None,
    preferred: str = "auto",
) -> Any:
    """按模式创建 Compute Backend；唯一动态引擎入口集中在 Compute 层。

    preferred="auto" 时，模型存在可执行 EquationProgram 且在其能力范围内，
    默认走 Equation IR 正式执行路径；否则由专业 Engine Backend 执行。
    """
    if preferred not in {"auto", "engine", "equation"}:
        raise ValueError(f"未知的 Compute Backend 偏好: {preferred!r}")
    if preferred != "engine" and _equation_backend_supported(plan):
        try:
            return create_equation_compute_backend(plan, state)
        except EquationBackendUnavailable:
            if preferred == "equation":
                raise
    create_engine = importlib.import_module("..model.engine_registry", __package__).create_engine

    try:
        engine = create_engine(mode, state, plan=plan, registry=registry)
    except TypeError as exc:
        # 兼容测试/旧插件替换的两参数 create_engine 工厂；生产入口接受 plan。
        if "plan" not in str(exc):
            raise
        try:
            engine = create_engine(mode, state, registry=registry)
        except TypeError as nested:
            if "registry" not in str(nested):
                raise
            engine = create_engine(mode, state)
    return EngineComputeBackend(engine)


class EquationBackendUnavailable(RuntimeError):
    """当模型没有可执行的 EquationProgram 时拒绝创建方程后端。"""


class EquationComputeBackend:
    """Equation IR 的正式执行后端。

    该后端只通过 CompiledModel.equation_program（CompiledEquationModel）执行：
    重新按时间/状态上下文编译方程程序，组装线性系统并调用数值后端求解。
    它不使用 Scene，也不回退到旧 Engine。
    """

    name = "equation-ir"

    def __init__(self, compiled: Any, state: Any = None) -> None:
        self._compiled = compiled
        self._state = state
        self._time = 0.0
        self._state_values: dict[str, float] = {}
        self._last_values: dict[str, float] = {}
        self._last_residual = 0.0
        self._diagnostics: dict[str, Any] = {}
        self._ensure_program()

    def _ensure_program(self) -> Any:
        program = getattr(self._compiled, "equation_program", None)
        if program is None:
            raise EquationBackendUnavailable("模型未编译出 EquationProgram")
        status = getattr(self._compiled, "equation_status", "compiled")
        if status == "failed":
            errors = [
                getattr(item, "to_dict", lambda: {})().get("message", str(item))
                for item in getattr(self._compiled, "equation_errors", ())
            ]
            raise EquationBackendUnavailable(
                "EquationProgram 编译失败: " + "; ".join(errors or ["未知错误"])
            )
        if status == "unsupported":
            raise EquationBackendUnavailable("模型没有可用的方程提供者")
        if getattr(program, "system", None) is None:
            raise EquationBackendUnavailable("EquationProgram 缺少可求解系统")
        if getattr(program.program, "errors", ()):
            raise EquationBackendUnavailable(
                "EquationProgram 含错误: "
                + "; ".join(item.message for item in program.program.errors)
            )
        return program

    @property
    def equation_model(self) -> Any:
        return self._ensure_program()

    @property
    def time(self) -> float:
        return self._time

    def _context(self, dt: float | None) -> Any:
        ir_module = importlib.import_module("..compiler.equations.ir", __package__)
        return ir_module.EquationContext(
            time=self._time,
            dt=dt,
            state=tuple(sorted(self._state_values.items())),
        )

    def _seed_transient_state(self) -> None:
        for edge in getattr(self._compiled, "edges", ()):
            kind = getattr(edge, "kind", "")
            params = getattr(edge, "params", {}) or {}
            if kind == "capacitor":
                self._state_values[f"v:{edge.id}"] = float(params.get("v0", 0.0))
            elif kind == "inductor":
                self._state_values[f"i:{edge.id}"] = float(params.get("initial", 0.0))

    def _solve(self, dt: float | None = None, *, collect: bool = True) -> dict[str, float]:
        backend_module = importlib.import_module("..compiler.equations.backend", __package__)
        compiler_module = importlib.import_module("..compiler.equations.compiler", __package__)
        GaussianEliminationBackend = backend_module.GaussianEliminationBackend
        EquationCompiler = compiler_module.EquationCompiler
        compiled_equation = EquationCompiler().compile(
            self._compiled, context=self._context(dt)
        )
        if compiled_equation.program.errors:
            raise EquationBackendUnavailable(
                "方程程序含错误: "
                + "; ".join(item.message for item in compiled_equation.program.errors)
            )
        solver_config = dict(getattr(compiled_equation, "solver_config", ()) or ())
        solver = GaussianEliminationBackend(
            singularity_tolerance=float(
                solver_config.get("singularity_tolerance", 1.0e-12)
            )
        )
        result = solver.solve(compiled_equation.system)
        self._last_values = result.as_dict()
        self._last_residual = float(result.residual)
        self._diagnostics = {
            "status": "ok",
            "program": compiled_equation.program.fingerprint(),
            "solver": result.method,
            "residual": result.residual,
            "variables": len(self._last_values),
        }
        if collect:
            self._collect_state()
        self._sync_state_view()
        return dict(self._last_values)

    def _node_voltage(self, node_id: str) -> float:
        return float(self._last_values.get(f"V({node_id})", 0.0))

    def _collect_state(self) -> None:
        for edge in getattr(self._compiled, "edges", ()):
            kind = getattr(edge, "kind", "")
            if kind == "capacitor":
                voltage = self._node_voltage(getattr(edge, "source", "")) - self._node_voltage(
                    getattr(edge, "target", "")
                )
                self._state_values[f"v:{edge.id}"] = voltage
            elif kind == "inductor":
                current = self._last_values.get(f"I({edge.id})")
                if current is not None:
                    self._state_values[f"i:{edge.id}"] = float(current)

    def _sync_state_view(self) -> None:
        state = self._state
        nodes = getattr(state, "nodes", None)
        if isinstance(nodes, Mapping):
            for node_id, value in self._last_values.items():
                if node_id.startswith("V(") and node_id.endswith(")"):
                    record = nodes.get(node_id[2:-1])
                    if record is not None:
                        record.data["value"] = float(value)
        edges = getattr(state, "edges", None)
        if isinstance(edges, Mapping):
            for edge_id, value in self._last_values.items():
                if edge_id.startswith("I(") and edge_id.endswith(")"):
                    record = edges.get(edge_id[2:-1])
                    if record is not None:
                        record.state["value"] = float(value)

    def initialize(self, compiled: Any = None) -> None:
        if compiled is not None:
            self._compiled = compiled
        self._ensure_program()
        self._time = 0.0
        self._state_values.clear()
        self._seed_transient_state()
        self._solve(None, collect=False)

    def step(self, dt: float, **kwargs: Any) -> Mapping[str, Any]:
        step_dt = float(dt)
        if step_dt < 0.0:
            raise ValueError("step dt 不能为负数")
        self._time += step_dt
        values = self._solve(step_dt)
        return {
            "time": self._time,
            "values": values,
            "residual": self._last_residual,
        }

    def solve(self) -> Mapping[str, Any]:
        return {
            "time": self._time,
            "values": self._solve(None),
            "residual": self._last_residual,
        }

    def diagnostics(self) -> Mapping[str, Any]:
        return dict(self._diagnostics)

    def capture_checkpoint(self) -> Mapping[str, Any]:
        return {
            "time": self._time,
            "state": tuple(sorted(self._state_values.items())),
        }

    def restore_checkpoint(self, payload: Mapping[str, Any]) -> None:
        self._time = float(payload.get("time", 0.0))
        raw_state = payload.get("state", ())
        self._state_values = {
            str(key): float(value) for key, value in dict(raw_state).items()
        }
        self._solve(None)

    def reset(self) -> None:
        self._time = 0.0
        self._state_values.clear()
        self._seed_transient_state()
        self._last_values.clear()
        self._last_residual = 0.0

    def zero_time(self) -> None:
        self._time = 0.0

    def dispose(self) -> None:
        self._last_values.clear()
        self._state_values.clear()
        self._diagnostics = {"status": "disposed"}


def create_equation_compute_backend(
    compiled: Any, state: Any = None
) -> EquationComputeBackend:
    """为已编译 EquationProgram 创建正式 Compute Backend。"""
    return EquationComputeBackend(compiled, state=state)
