"""Compute Backend 装配：把 EngineRegistry 引擎适配为 Runtime 的正式后端。

Runtime 只依赖 :class:`netlab.core.contracts.compute.ComputeBackend` 协议；
引擎工厂的查找与创建集中在本模块，Runtime 不再动态导入
`core.model.engine_registry`，也不再把 Scene 当作运行态权威。
"""

from __future__ import annotations

import importlib
import math
from typing import Any, Mapping

from .dae import DaeIntegrator
from .integration import capacitor_companion, normalize_integration
from .numerics.linear import LinearSystemSolver
from .numerics.nonlinear import NonlinearSolver
from .waveform import waveform_value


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
    {
        "resistor",
        "capacitor",
        "inductor",
        "vsource",
        "isource",
        "diode",
        "zener",
        "opamp",
        "comparator",
        "switch",
        "vcvs",
        "vccs",
    }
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
        from ..domain.circuit_lowering import lower_circuit_model

        lowered = lower_circuit_model(
            getattr(plan, "nodes", ()),
            getattr(plan, "edges", ()),
            getattr(plan, "blocks", ()),
        )
        if lowered.diagnostics:
            return False
        return all(
            str(getattr(element, "kind", "")).lower() in _EQUATION_CIRCUIT_EDGE_KINDS
            for element in lowered.elements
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
    if plan is not None and hasattr(plan, "order") and hasattr(plan, "nodes"):
        from ..common.limits import ComputeError

        expected = tuple(getattr(plan, "order", ()))
        node_ids = tuple(node.id for node in plan.nodes)
        if len(expected) != len(node_ids) or set(expected) != set(node_ids):
            raise ComputeError("编译计划与场景节点不一致")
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


class _DaeResidualProblem:
    """把残差系统与当前时间离散系数适配为 Newton 求解问题。"""

    def __init__(
        self,
        system: Any,
        *,
        alpha: Mapping[str, float],
        beta: Mapping[str, float],
        time: float,
        waveform: Any,
    ) -> None:
        import numpy as np

        self._system = system
        self._np = np
        self.size = len(system.residuals)
        self._alpha = np.array(
            [float(alpha.get(name, 0.0)) for name in system.variables],
            dtype=float,
        )
        self._beta = np.array(
            [float(beta.get(name, 0.0)) for name in system.variables],
            dtype=float,
        )
        self._time = float(time)
        self._waveform = waveform
        self._gmin_entries: list[tuple[int, int]] = []
        for row, equation in enumerate(system.residuals):
            name = str(getattr(equation, "name", ""))
            if not (name.startswith("KCL(") and name.endswith(")")):
                continue
            var_name = f"V({name[4:-1]})"
            try:
                col = system.index_of(var_name)
            except (KeyError, ValueError):
                continue
            self._gmin_entries.append((row, col))

    def evaluate(
        self,
        x: Any,
        *,
        gmin: float = 0.0,
        source_scale: float = 1.0,
        iteration: int = 0,
    ) -> tuple[Any, Any]:
        np = self._np
        x_array = np.asarray(x, dtype=float)
        dots = {
            name: float(self._alpha[index] * x_array[index] + self._beta[index])
            for index, name in enumerate(self._system.variables)
        }
        evaluation = self._system.evaluate(
            x_array,
            dots=dots,
            time=self._time,
            waveform=self._waveform,
            source_scale=source_scale,
        )
        residual = np.asarray(evaluation.residuals, dtype=float)
        jacobian = np.zeros((self.size, self.size), dtype=float)
        for row, entries in enumerate(evaluation.jacobian_x):
            for col, value in entries:
                jacobian[row, col] += value
        for row, entries in enumerate(evaluation.jacobian_dot):
            for col, value in entries:
                jacobian[row, col] += self._alpha[col] * value
        if gmin:
            for row, col in self._gmin_entries:
                residual[row] += gmin * x_array[col]
                jacobian[row, col] += gmin
        return residual, jacobian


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
        self._equation_compiler: Any = None
        self._equation_context_type: Any = None
        self._gaussian_backend_type: Any = None
        self._history_dt: float | None = None
        self._dae_system: Any = None
        self._dae_integrator: DaeIntegrator | None = None
        self._dae_program: Any = None
        self._dae_residual_module: Any = None
        self._dae_ready = False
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
    def execution_plan(self) -> Any:
        """兼容引擎探测：方程后端直接使用 CompiledModel 执行计划。"""
        return self._compiled

    @property
    def node_map(self) -> dict[str, int]:
        return {
            node_id: index
            for index, node_id in enumerate(getattr(self._compiled, "order", ()))
        }

    @property
    def equation_model(self) -> Any:
        return self._ensure_program()

    @property
    def time(self) -> float:
        return self._time

    def _prepare_history(self, dt: float | None) -> None:
        """Gear2 遇到步长变化时丢弃多步历史，回退为启动步（与 legacy 引擎一致）。"""
        if dt is None or dt <= 0:
            return
        if self._integration() != "gear2":
            self._history_dt = None
            return
        if self._history_dt is not None and self._history_dt != dt:
            for key in tuple(self._state_values):
                if key.startswith(("v1:", "v2:", "i1:", "i2:")):
                    del self._state_values[key]
        self._history_dt = dt

    def _context(self, dt: float | None) -> Any:
        self._prepare_history(dt)
        context_type = self._context_type()
        return context_type(
            time=self._time,
            dt=dt,
            state=tuple(sorted(self._state_values.items())),
            integration=getattr(self._compiled, "integration", None),
        )

    def _context_type(self) -> Any:
        if self._equation_context_type is None:
            ir_module = importlib.import_module("..compiler.equations.ir", __package__)
            self._equation_context_type = ir_module.EquationContext
        return self._equation_context_type

    def _seed_transient_state(self) -> None:
        self._history_dt = None
        for edge in getattr(self._compiled, "edges", ()):
            kind = getattr(edge, "kind", "")
            params = getattr(edge, "params", {}) or {}
            if kind == "capacitor":
                self._state_values[f"v:{edge.id}"] = float(params.get("v0", 0.0))
            elif kind == "inductor":
                self._state_values[f"v:{edge.id}"] = 0.0
                self._state_values[f"i:{edge.id}"] = float(params.get("initial", 0.0))

    def _solve(self, dt: float | None = None, *, collect: bool = True) -> dict[str, float]:
        if self._dae_ready:
            if dt is None or dt <= 0.0:
                return self._solve_dae_dc()
            return self._solve_dae_transient(dt, collect=collect)
        if self._gaussian_backend_type is None:
            backend_module = importlib.import_module("..compiler.equations.backend", __package__)
            self._gaussian_backend_type = backend_module.GaussianEliminationBackend
        if self._equation_compiler is None:
            compiler_module = importlib.import_module("..compiler.equations.compiler", __package__)
            self._equation_compiler = compiler_module.EquationCompiler()
        compiled_equation = self._equation_compiler.compile(
            self._compiled, context=self._context(dt)
        )
        if compiled_equation.program.errors:
            raise EquationBackendUnavailable(
                "方程程序含错误: "
                + "; ".join(item.message for item in compiled_equation.program.errors)
            )
        solver_config = dict(getattr(compiled_equation, "solver_config", ()) or ())
        solver = self._gaussian_backend_type(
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
            self._collect_state(dt)
        self._sync_state_view()
        return dict(self._last_values)

    def _prepare_dae(self) -> None:
        """编译一次 DAE 残差程序并构建残差系统（仅电路模式）。"""
        if getattr(self._compiled, "mode", "") != "circuit":
            self._dae_ready = False
            return
        if self._equation_compiler is None:
            compiler_module = importlib.import_module(
                "..compiler.equations.compiler", __package__
            )
            self._equation_compiler = compiler_module.EquationCompiler()
        if self._dae_residual_module is None:
            self._dae_residual_module = importlib.import_module(
                "..compiler.equations.residual", __package__
            )
        context_type = self._context_type()
        context = context_type(
            time=0.0,
            dt=None,
            state=(),
            integration=getattr(self._compiled, "integration", None),
            dae=True,
        )
        compiled_equation = self._equation_compiler.compile(
            self._compiled, context=context
        )
        if compiled_equation.program.errors:
            raise EquationBackendUnavailable(
                "方程程序含错误: "
                + "; ".join(item.message for item in compiled_equation.program.errors)
            )
        system = self._dae_residual_module.residual_system_from_program(
            compiled_equation.program
        )
        if len(system.variables) != len(system.residuals):
            raise EquationBackendUnavailable(
                f"DAE 残差系统变量数({len(system.variables)})与方程数({len(system.residuals)})不一致"
            )
        self._dae_system = system
        self._dae_program = compiled_equation.program
        self._dae_integrator = DaeIntegrator(
            method=self._integration(), variable_names=system.variables
        )
        self._dae_integrator.reset(system.initial_state())
        self._dae_ready = True

    def _reset_dae_integrator(self, values: Mapping[str, float] | None = None) -> None:
        if self._dae_integrator is None or self._dae_system is None:
            return
        seed = dict(values or {})
        seed.update(self._dae_system.initial_state())
        self._dae_integrator.reset(seed)

    def _solve_dae_dc(self) -> dict[str, float]:
        import numpy as np

        from ..common.limits import ComputeError

        system = self._dae_system
        if system is None:
            raise EquationBackendUnavailable("DAE 残差系统尚未初始化")
        problem = _DaeResidualProblem(
            system,
            alpha={},
            beta={},
            time=self._time,
            waveform=waveform_value,
        )
        initial = np.array(
            [float(self._last_values.get(name, 0.0)) for name in system.variables],
            dtype=float,
        )
        solver = NonlinearSolver()
        result = solver.solve(
            problem,
            initial,
            dt=1.0,
            is_nonlinear=bool(system.is_nonlinear),
            sparse=False,
            name_for_index=lambda index: system.variables[index],
            step_limiter=(
                self._dae_step_limiter(system) if system.is_nonlinear else None
            ),
        )
        if not result.converged:
            raise ComputeError(
                f"DAE 直流工作点求解未收敛（残差 {result.residual:.3g}，状态 {result.status}）"
            )
        values = {
            name: float(result.solution[index])
            for index, name in enumerate(system.variables)
        }
        self._last_values = values
        self._last_residual = float(result.residual)
        self._diagnostics = {
            "status": "ok",
            "program": self._dae_program.fingerprint(),
            "solver": "newton",
            "iterations": result.iterations,
            "converged": result.converged,
            "method": "dc",
        }
        self._sync_state_view()
        return dict(values)

    def _solve_dae_transient(
        self, dt: float, *, collect: bool = True
    ) -> dict[str, float]:
        import numpy as np

        from ..common.limits import ComputeError

        if self._dae_system is None or self._dae_integrator is None:
            self._prepare_dae()
        system = self._dae_system
        integrator = self._dae_integrator
        if system is None or integrator is None:
            raise EquationBackendUnavailable("DAE 残差系统尚未初始化")
        self._prepare_history(dt)
        coefficients = integrator.coefficients(dt)
        alpha = {name: pair[0] for name, pair in coefficients.items()}
        beta = {name: pair[1] for name, pair in coefficients.items()}
        problem = _DaeResidualProblem(
            system,
            alpha=alpha,
            beta=beta,
            time=self._time,
            waveform=waveform_value,
        )
        state = integrator.state_values()
        initial = np.array(
            [float(state.get(name, 0.0)) for name in system.variables],
            dtype=float,
        )
        solver = NonlinearSolver()
        result = solver.solve(
            problem,
            initial,
            dt=dt,
            is_nonlinear=bool(system.is_nonlinear),
            sparse=False,
            name_for_index=lambda index: system.variables[index],
            step_limiter=(
                self._dae_step_limiter(system) if system.is_nonlinear else None
            ),
        )
        if not result.converged:
            raise ComputeError(
                f"DAE 瞬态求解未收敛（残差 {result.residual:.3g}，状态 {result.status}）"
            )
        values = {
            name: float(result.solution[index])
            for index, name in enumerate(system.variables)
        }
        integrator.advance(values, dt)
        self._last_values = values
        self._last_residual = float(result.residual)
        self._diagnostics = {
            "status": "ok",
            "program": self._dae_program.fingerprint(),
            "solver": "newton",
            "iterations": result.iterations,
            "converged": result.converged,
            "method": integrator.method,
        }
        if collect:
            self._sync_dae_state_values(values, integrator)
        self._sync_state_view()
        return dict(values)

    def _dae_step_limiter(self, system: Any):
        """PN 结电压限幅钩子：复用 Diode._limit 的对数阻尼逻辑。"""
        index = {name: position for position, name in enumerate(system.variables)}
        junctions: list[tuple[int, int, float, float]] = []
        for edge in getattr(self._compiled, "edges", ()):
            kind = str(getattr(edge, "kind", "")).lower()
            if kind not in {"diode", "zener"}:
                continue
            params = getattr(edge, "params", {}) or {}
            rs = float(params.get("rs", 0.0) or 0.0)
            junction_name = (
                f"Vj({edge.id})" if rs > 0.0 else f"V({edge.source})"
            )
            if junction_name not in index:
                continue
            b_name = f"V({edge.target})"
            if b_name not in index:
                continue
            thermal = 0.025852 * max(float(params.get("n", 1.0) or 1.0), 1e-9)
            saturation = max(
                float(params.get("Is", params.get("saturation", 1e-12)) or 1e-12),
                1e-30,
            )
            junctions.append((index[junction_name], index[b_name], thermal, saturation))
        if not junctions:
            return None

        def _limit(value: float, candidate: Any):
            result = candidate.copy()
            for j_index, b_index, thermal, saturation in junctions:
                old_vd = float(candidate[j_index] - candidate[b_index])
                old_guess = float(value[j_index] - value[b_index])
                vcrit = thermal * math.log(thermal / (math.sqrt(2.0) * saturation))
                if not math.isfinite(old_vd):
                    limited = old_guess
                elif old_vd > vcrit and abs(old_vd - old_guess) > 2.0 * thermal:
                    if old_guess > 0.0:
                        argument = 1.0 + (old_vd - old_guess) / thermal
                        limited = (
                            old_guess + thermal * math.log(argument)
                            if argument > 0.0
                            else old_guess
                        )
                    else:
                        argument = old_vd / thermal
                        limited = (
                            thermal * math.log(argument)
                            if argument > 0.0
                            else old_guess
                        )
                else:
                    limited = old_vd
                if limited != old_vd:
                    result[j_index] += limited - old_vd
            return result

        return _limit

    def _sync_dae_state_values(
        self, values: Mapping[str, float], integrator: DaeIntegrator
    ) -> None:
        """把 DAE 解同步到兼容状态视图；不再做第二套伴随计算。"""
        xdot = dict(getattr(integrator, "_xdot_prev", {}) or {})
        for edge in getattr(self._compiled, "edges", ()):
            kind = str(getattr(edge, "kind", "")).lower()
            if kind not in {"capacitor", "inductor"}:
                continue
            params = getattr(edge, "params", {}) or {}
            va = float(values.get(f"V({edge.source})", 0.0))
            vb = float(values.get(f"V({edge.target})", 0.0))
            if kind == "capacitor":
                capacitance = float(
                    params.get("C", params.get("capacitance", 1.0e-6)) or 1.0e-6
                )
                dvdt = float(
                    xdot.get(f"V({edge.source})", 0.0)
                    - xdot.get(f"V({edge.target})", 0.0)
                )
                voltage = va - vb
                current = capacitance * dvdt
            else:
                inductance = float(
                    params.get("L", params.get("inductance", 1.0e-3)) or 1.0e-3
                )
                branch = f"I({edge.id})"
                current = float(values.get(branch, 0.0))
                voltage = inductance * float(xdot.get(branch, 0.0))
            self._push_history("v", edge.id, voltage)
            self._push_history("i", edge.id, current)
            self._state_values[f"v:{edge.id}"] = voltage
            self._state_values[f"i:{edge.id}"] = current

    def _node_voltage(self, node_id: str) -> float:
        return float(self._last_values.get(f"V({node_id})", 0.0))

    def _integration(self) -> str:
        return normalize_integration(getattr(self._compiled, "integration", None))

    def _history_depth(self, prefix: str, edge_id: str) -> int:
        return 1 if f"{prefix}1:{edge_id}" in self._state_values else 0

    def _push_history(self, prefix: str, edge_id: str, value: float) -> None:
        key = f"{prefix}:{edge_id}"
        one = f"{prefix}1:{edge_id}"
        two = f"{prefix}2:{edge_id}"
        if key in self._state_values:
            if one in self._state_values:
                self._state_values[two] = self._state_values[one]
            self._state_values[one] = self._state_values[key]
        self._state_values[key] = float(value)

    def _collect_state(self, dt: float | None) -> None:
        if dt is None or dt <= 0.0:
            return
        method = self._integration()
        for edge in getattr(self._compiled, "edges", ()):
            kind = getattr(edge, "kind", "")
            params = getattr(edge, "params", {}) or {}
            if kind == "capacitor":
                capacitance = float(params.get("C", 1.0e-6))
                voltage = self._node_voltage(
                    getattr(edge, "source", "")
                ) - self._node_voltage(getattr(edge, "target", ""))
                previous_v = self._state_values.get(
                    f"v:{edge.id}", float(params.get("v0", 0.0))
                )
                conductance, rhs = capacitor_companion(
                    capacitance,
                    dt,
                    method,
                    self._history_depth("v", edge.id),
                    previous_v,
                    self._state_values.get(f"i:{edge.id}"),
                    self._state_values.get(f"v1:{edge.id}"),
                )
                current = conductance * voltage - rhs
                self._push_history("v", edge.id, voltage)
                self._push_history("i", edge.id, current)
            elif kind == "inductor":
                current = self._last_values.get(f"I({edge.id})")
                if current is None:
                    continue
                voltage = self._node_voltage(
                    getattr(edge, "source", "")
                ) - self._node_voltage(getattr(edge, "target", ""))
                self._push_history("v", edge.id, voltage)
                self._push_history("i", edge.id, float(current))

    def _sync_state_view(self) -> None:
        state = self._state
        clock = getattr(state, "clock", None)
        if clock is not None and hasattr(clock, "time"):
            clock.time = self._time
        nodes = getattr(state, "nodes", None)
        if isinstance(nodes, Mapping):
            for node in getattr(self._compiled, "nodes", ()):
                value = self._last_values.get(node.name)
                if value is None:
                    value = self._last_values.get(f"V({node.id})")
                record = nodes.get(node.id)
                if record is not None and value is not None:
                    record.data["value"] = float(value)
                    if getattr(self._compiled, "mode", "") == "circuit":
                        record.data["voltage"] = float(value)
        edges = getattr(state, "edges", None)
        if isinstance(edges, Mapping):
            for edge in getattr(self._compiled, "edges", ()):
                value = self._last_values.get(f"I({edge.id})")
                record = edges.get(edge.id)
                if record is not None and value is not None:
                    record.state["value"] = float(value)

    def initialize(self, compiled: Any = None) -> None:
        if compiled is not None:
            self._compiled = compiled
        self._ensure_program()
        self._time = 0.0
        self._state_values.clear()
        self._dae_ready = False
        self._dae_system = None
        self._dae_integrator = None
        self._dae_program = None
        self._seed_transient_state()
        self._prepare_dae()
        self._solve(None, collect=False)
        if self._dae_ready:
            self._reset_dae_integrator(self._last_values)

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

    def operating_point(self) -> dict[str, Any]:
        """DC 工作点：检查点保护内解 F(0, x, 0, u(0), p)=0，不推进瞬态历史。"""
        result, _ = self._operating_point_snapshot()
        return result

    def _operating_point_snapshot(
        self,
    ) -> tuple[dict[str, Any], dict[str, float]]:
        checkpoint = self.capture_checkpoint()
        previous_values = dict(self._last_values)
        previous_residual = self._last_residual
        try:
            self._time = 0.0
            self._solve(None, collect=False)
            dc_values = dict(self._last_values)
            node_voltages: dict[str, float] = {}
            for node in getattr(self._compiled, "nodes", ()):
                display_name = getattr(node, "name", None) or str(node.id)
                if getattr(node, "kind", "") == "ground":
                    node_voltages[str(display_name)] = 0.0
                else:
                    node_voltages[str(display_name)] = float(
                        self._last_values.get(f"V({node.id})", 0.0)
                    )
            elements: dict[str, dict[str, float]] = {}
            for edge in getattr(self._compiled, "edges", ()):
                va = float(self._last_values.get(f"V({edge.source})", 0.0))
                vb = float(self._last_values.get(f"V({edge.target})", 0.0))
                voltage = va - vb
                kind = str(getattr(edge, "kind", "")).lower()
                current = float(self._last_values.get(f"I({edge.id})", 0.0))
                if kind == "resistor":
                    resistance = float((getattr(edge, "params", {}) or {}).get("R", 1000.0))
                    current = voltage / resistance if resistance else 0.0
                elif kind == "capacitor":
                    current = 0.0
                elif kind == "isource":
                    from .waveform import waveform_value

                    current = float(waveform_value(getattr(edge, "params", {}) or {}, 0.0))
                elements[str(edge.name)] = {
                    "current": float(current),
                    "voltage_difference": voltage,
                    "power": float(voltage * current),
                }
            return (
                {
                    "time": 0.0,
                    "node_voltages": node_voltages,
                    "elements": elements,
                    "iterations": 1,
                    "matrix_size": len(self._last_values),
                    "residual": float(self._last_residual),
                    "strategies": ["equation-ir"],
                    "sparse": False,
                },
                dc_values,
            )
        finally:
            self.restore_checkpoint(checkpoint)
            self._last_values = previous_values
            self._last_residual = previous_residual

    def ac_sweep(
        self,
        frequencies: list[float],
        *,
        input_source: str | None = None,
        probes: list[str] | None = None,
    ) -> dict[str, Any]:
        """AC 小信号扫频：DC 工作点线性化后解 (F_x + jωF_ẋ)Δx = -F_u。"""
        import math as _math
        import numpy as _np

        from ..common.limits import ComputeError, ValidationError

        freqs = [float(item) for item in frequencies]
        if not freqs:
            raise ValidationError("AC 扫频至少需要一个频率点")
        if any(not _math.isfinite(item) or item <= 0.0 for item in freqs):
            raise ValidationError("AC 频率必须为正的有限数")
        if any(freqs[index] >= freqs[index + 1] for index in range(len(freqs) - 1)):
            raise ValidationError("AC 频率必须严格递增")

        edges = list(getattr(self._compiled, "edges", ()))
        sources = [
            edge
            for edge in edges
            if str(getattr(edge, "kind", "")).lower() in ("vsource", "isource")
        ]
        if not sources:
            raise ComputeError("AC 分析需要至少一个独立源作为激励")
        if input_source is None:
            input_edge = sources[0]
        else:
            matches = [edge for edge in sources if edge.name == input_source]
            if not matches:
                raise ComputeError(f"AC 分析找不到激励源 {input_source!r}")
            input_edge = matches[0]

        if getattr(self._compiled, "mode", "") != "circuit":
            raise ComputeError("AC 小信号分析仅支持 circuit 模式")

        op, dc_values = self._operating_point_snapshot()
        if self._equation_compiler is None or self._dae_residual_module is None:
            self._prepare_dae()
        context_type = self._context_type()
        context = context_type(
            time=0.0,
            dt=None,
            state=(),
            integration=getattr(self._compiled, "integration", None),
            dae=True,
            input_source=input_edge.id,
        )
        compiled_equation = self._equation_compiler.compile(
            self._compiled, context=context
        )
        if compiled_equation.program.errors:
            raise EquationBackendUnavailable(
                "AC 方程程序含错误: "
                + "; ".join(item.message for item in compiled_equation.program.errors)
            )
        system = self._dae_residual_module.residual_system_from_program(
            compiled_equation.program
        )
        if len(system.variables) != len(system.residuals):
            raise ComputeError(
                f"AC 残差系统变量数({len(system.variables)})与方程数({len(system.residuals)})不一致"
            )
        size = len(system.variables)
        index = {name: position for position, name in enumerate(system.variables)}
        x0 = _np.array(
            [float(dc_values.get(name, 0.0)) for name in system.variables],
            dtype=float,
        )
        evaluation = system.evaluate(
            x0,
            dots={},
            time=0.0,
            inputs={input_edge.id: 0.0},
            waveform=waveform_value,
        )

        def _dense(rows: Any) -> "_np.ndarray":
            matrix = _np.zeros((size, size), dtype=float)
            for row_index, entries in enumerate(rows):
                for column, value in entries:
                    matrix[row_index, column] += float(value)
            return matrix

        fx = _dense(evaluation.jacobian_x)
        fdot = _dense(evaluation.jacobian_dot)
        fu = _np.zeros(size, dtype=float)
        input_key = input_edge.id
        for row_index, entries in enumerate(evaluation.jacobian_u):
            for name, value in entries:
                if name == input_key:
                    fu[row_index] += float(value)
        rhs = -fu

        node_names = {node.id: getattr(node, "name", node.id) for node in self._compiled.nodes}
        names_to_id = {node_names[node.id]: node.id for node in self._compiled.nodes}
        elements_by_name = {edge.name: edge for edge in edges}

        def _node_index(node_id: str) -> int | None:
            return index.get(f"V({node_id})")

        def _probe_value(token: str, omega: float, solution: "_np.ndarray") -> complex:
            node_id = token if token in node_names else names_to_id.get(token)
            if node_id is not None:
                position = _node_index(node_id)
                return complex(solution[position]) if position is not None else 0j
            edge = elements_by_name.get(token)
            if edge is None:
                raise ComputeError(f"AC 探针不存在：{token!r}")
            kind = str(getattr(edge, "kind", "")).lower()
            a = _node_index(edge.source)
            b = _node_index(edge.target)
            va = solution[a] if a is not None else 0j
            vb = solution[b] if b is not None else 0j
            params = getattr(edge, "params", {}) or {}
            if kind == "resistor":
                resistance = float(params.get("R", 1000.0))
                return complex((va - vb) / resistance) if resistance else 0j
            if kind == "capacitor":
                return complex(
                    1j * omega * float(params.get("C", 1.0e-6)) * (va - vb)
                )
            branch = index.get(f"I({edge.id})")
            if branch is not None:
                return complex(solution[branch])
            if kind == "isource":
                return 1.0 + 0j if edge is input_edge else 0j
            return complex(0.0)

        if probes:
            wanted = list(probes)
            for token in wanted:
                if (
                    token not in node_names
                    and token not in names_to_id
                    and token not in elements_by_name
                ):
                    raise ComputeError(f"AC 探针不存在：{token!r}")
        else:
            wanted = [node.id for node in self._compiled.nodes if node.kind != "ground"] + [
                edge.name
                for edge in edges
                if str(getattr(edge, "kind", "")).lower()
                in ("resistor", "capacitor", "inductor", "vsource", "isource")
            ]

        results: dict[str, dict[str, list[float]]] = {
            token: {"real": [], "imag": [], "magnitude": [], "phase_deg": [], "db": []}
            for token in wanted
        }
        solver = LinearSystemSolver(what="AC 小信号系统")
        name_for_index = lambda position: system.variables[position]
        for freq in freqs:
            omega = 2.0 * _math.pi * freq
            solution = solver.solve_complex(
                fx + 1j * omega * fdot,
                rhs,
                sparse=False,
                name_for_index=name_for_index,
            )
            for token in wanted:
                value = _probe_value(token, omega, solution)
                magnitude = float(abs(value))
                row = results[token]
                row["real"].append(float(value.real))
                row["imag"].append(float(value.imag))
                row["magnitude"].append(magnitude)
                row["phase_deg"].append(
                    float(_math.degrees(_math.atan2(value.imag, value.real)))
                )
                row["db"].append(20.0 * _math.log10(max(magnitude, 1.0e-30)))
        return {
            "frequencies": freqs,
            "input": input_edge.name,
            "probes": results,
            "operating_point": {
                "iterations": int(op["iterations"]),
                "node_voltages": {
                    str(name): float(value)
                    for name, value in op["node_voltages"].items()
                },
            },
        }

    def diagnostics(self) -> Mapping[str, Any]:
        return dict(self._diagnostics)

    def stats(self) -> dict[str, Any]:
        """提供与旧引擎同形的非空运行统计，供 Runtime/UI 观测。"""
        return {
            "backend": self.name,
            "mode": getattr(self._compiled, "mode", ""),
            "time": self._time,
            "variables": len(self._last_values),
            "residual": self._last_residual,
        }

    def probes(self, *, by_id: bool = False) -> dict[str, float]:
        """按通道键导出节点电压/支路电流，保持旧引擎探针契约。"""
        values: dict[str, float] = {}
        for node in getattr(self._compiled, "nodes", ()):
            ident = node.id if by_id else node.name
            value = self._last_values.get(node.name)
            if value is None:
                value = self._last_values.get(f"V({node.id})")
            if value is not None:
                values[f"n:{ident}:voltage"] = float(value)
        for edge in getattr(self._compiled, "edges", ()):
            ident = edge.id if by_id else edge.name
            value = self._last_values.get(f"I({edge.id})")
            if value is not None:
                values[f"e:{ident}:current"] = float(value)
        return values

    def set_time(self, value: float) -> None:
        self._time = float(value)

    def capture_checkpoint(self) -> Mapping[str, Any]:
        nodes: dict[str, Any] = {}
        for node_id, record in getattr(self._state, "nodes", {}).items():
            nodes[str(node_id)] = {
                "data": dict(getattr(record, "data", {}) or {}),
                "state": dict(getattr(record, "state", {}) or {}),
                "inputs": dict(getattr(record, "inputs", {}) or {}),
            }
        edges: dict[str, Any] = {}
        for edge_id, record in getattr(self._state, "edges", {}).items():
            edges[str(edge_id)] = {"state": dict(getattr(record, "state", {}) or {})}
        return {
            "time": self._time,
            "state": tuple(sorted(self._state_values.items())),
            "nodes": nodes,
            "edges": edges,
            "history_dt": self._history_dt,
            "values": dict(self._last_values),
            "dae": (
                self._dae_integrator.capture()
                if self._dae_integrator is not None
                else None
            ),
        }

    def restore_checkpoint(self, payload: Mapping[str, Any]) -> None:
        self._time = float(payload.get("time", 0.0))
        raw_state = payload.get("state", ())
        self._state_values = {
            str(key): float(value) for key, value in dict(raw_state).items()
        }
        self._history_dt = None
        # 恢复后只做一次“按恢复态评估”的求解：默认 collect=True 会用 DC 解
        # 覆盖刚恢复的电容/电感状态，导致快照连续仿真失效。
        self._solve(None, collect=False)
        # _solve 会按当前解刷新记录视图；这里再以快照为准覆盖节点/边状态，
        # 保证 capture_checkpoint 与保存时一致（尤其是电容/电感支路电流）。
        nodes = payload.get("nodes")
        if isinstance(nodes, Mapping):
            for node_id, values in nodes.items():
                record = getattr(self._state, "nodes", {}).get(str(node_id))
                if record is None or not isinstance(values, Mapping):
                    continue
                record.data = dict(values.get("data") or {})
                record.state = dict(values.get("state") or {})
                record.inputs = dict(values.get("inputs") or {})
        edges = payload.get("edges")
        if isinstance(edges, Mapping):
            for edge_id, values in edges.items():
                record = getattr(self._state, "edges", {}).get(str(edge_id))
                if record is None or not isinstance(values, Mapping):
                    continue
                record.state = dict(values.get("state") or {})
        restored_values = payload.get("values")
        if isinstance(restored_values, Mapping):
            self._last_values = {
                str(key): float(value) for key, value in restored_values.items()
            }
        dae_snapshot = payload.get("dae")
        if isinstance(dae_snapshot, Mapping) and self._dae_integrator is None:
            self._prepare_dae()
        if (
            self._dae_integrator is not None
            and isinstance(dae_snapshot, Mapping)
        ):
            self._dae_integrator.restore(dae_snapshot)
        restored_history_dt = payload.get("history_dt")
        if restored_history_dt is not None:
            self._history_dt = float(restored_history_dt)

    def reset(self) -> None:
        self._time = 0.0
        self._state_values.clear()
        self._seed_transient_state()
        self._last_values.clear()
        self._last_residual = 0.0
        self._history_dt = None
        self._diagnostics.clear()
        if self._dae_integrator is not None and self._dae_system is not None:
            self._dae_integrator.reset(self._dae_system.initial_state())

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
