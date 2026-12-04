"""机械域最小外部插件示例（plugin_api 2.0）。

演示声明式注册协议和原生引擎生命周期：注册 mechanical 领域、force/velocity
端口类型、mass/spring/damper 组件、方程提供者、显式 Euler 求解器，并提供
一个可独立编译、运行的最小质量-弹簧-阻尼引擎。它不替换内置
signal/circuit/vector 引擎，也不修改 CompiledModel 的解析路径。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from netlab.plugin_api.v2 import (
    ComponentSpec,
    DomainSpec,
    EngineSpec,
    EquationProviderSpec,
    PluginContextV2,
    PortTypeSpec,
    SolverSpec,
)



@dataclass(frozen=True)
class _MassSpec:
    node_id: str
    mass: float
    x0: float
    v0: float
    force: float


@dataclass(frozen=True)
class _SpringSpec:
    edge_id: str
    source: str
    target: str
    stiffness: float
    rest_length: float


@dataclass(frozen=True)
class _DamperSpec:
    edge_id: str
    source: str
    target: str
    damping: float


@dataclass(frozen=True)
class _MechanicalCompiled:
    mode: str
    masses: tuple[_MassSpec, ...]
    springs: tuple[_SpringSpec, ...]
    dampers: tuple[_DamperSpec, ...]


class _MechanicalModel:
    """最小质量-弹簧-阻尼模型：从 Scene 读取结构，编译为不可变参数表。"""

    mode = "mechanical_demo"

    def __init__(self, scene: Any) -> None:
        self._nodes = tuple(scene.nodes.values())
        self._edges = tuple(scene.edges.values())

    def compile(self) -> _MechanicalCompiled:
        masses: list[_MassSpec] = []
        for record in self._nodes:
            if record.kind != "mass":
                raise ValueError(f"mechanical_demo 不支持的节点类型：{record.kind}")
            params = dict(record.params or {})
            mass = float(params.get("m", 1.0))
            if mass <= 0.0:
                raise ValueError(f"质量 {record.name!r} 的 m 必须大于 0")
            masses.append(
                _MassSpec(
                    node_id=record.id,
                    mass=mass,
                    x0=float(params.get("x0", 0.0)),
                    v0=float(params.get("v0", 0.0)),
                    force=float(params.get("force", 0.0)),
                )
            )
        node_ids = {mass.node_id for mass in masses}
        springs: list[_SpringSpec] = []
        dampers: list[_DamperSpec] = []
        for record in self._edges:
            if not record.enabled:
                continue
            if record.kind not in ("spring", "damper"):
                raise ValueError(f"mechanical_demo 不支持的连接类型：{record.kind}")
            if record.source not in node_ids or record.target not in node_ids:
                raise ValueError(f"连接 {record.id!r} 引用了不存在的质量节点")
            params = dict(record.params or {})
            if record.kind == "spring":
                stiffness = float(params.get("k", 1.0))
                if stiffness <= 0.0:
                    raise ValueError(f"弹簧 {record.id!r} 的 k 必须大于 0")
                springs.append(
                    _SpringSpec(
                        edge_id=record.id,
                        source=record.source,
                        target=record.target,
                        stiffness=stiffness,
                        rest_length=float(params.get("rest", 0.0)),
                    )
                )
            else:
                damping = float(params.get("c", 1.0))
                if damping < 0.0:
                    raise ValueError(f"阻尼 {record.id!r} 的 c 不能为负")
                dampers.append(
                    _DamperSpec(
                        edge_id=record.id,
                        source=record.source,
                        target=record.target,
                        damping=damping,
                    )
                )
        return _MechanicalCompiled(
            mode=self.mode,
            masses=tuple(masses),
            springs=tuple(springs),
            dampers=tuple(dampers),
        )

    def create_runtime(
        self,
        compiled: _MechanicalCompiled,
        *,
        initial_state: Any = None,
        block_instances: Any = None,
        solver_options: Any = None,
    ) -> "_MechanicalRuntime":
        return _MechanicalRuntime(compiled, initial_state=initial_state)


class _MechanicalRuntime:
    """显式（半隐式）Euler 运行时：先更新速度，再用新速度更新位置。"""

    def __init__(self, compiled: _MechanicalCompiled, *, initial_state: Any = None) -> None:
        self.compiled = compiled
        self.engine = self
        self.scene = None
        self.time = 0.0
        self.steps = 0
        self._initial = {
            mass.node_id: {"x": mass.x0, "v": mass.v0} for mass in compiled.masses
        }
        self._state = {node_id: dict(values) for node_id, values in self._initial.items()}
        if isinstance(initial_state, dict):
            nodes = initial_state.get("nodes")
            if isinstance(nodes, dict):
                for node_id, values in nodes.items():
                    if node_id in self._state and isinstance(values, dict):
                        state = values.get("state")
                        if isinstance(state, dict):
                            if "x" in state:
                                self._state[node_id]["x"] = float(state["x"])
                            if "v" in state:
                                self._state[node_id]["v"] = float(state["v"])

    def step(self, dt: float, *, deadline: float | None = None) -> dict[str, Any]:
        dt = float(dt)
        if dt <= 0.0:
            raise ValueError("dt 必须大于 0")
        forces = {mass.node_id: mass.force for mass in self.compiled.masses}
        for spring in self.compiled.springs:
            source = self._state[spring.source]
            target = self._state[spring.target]
            force = spring.stiffness * (
                (source["x"] - target["x"]) - spring.rest_length
            )
            forces[spring.source] -= force
            forces[spring.target] += force
        for damper in self.compiled.dampers:
            source = self._state[damper.source]
            target = self._state[damper.target]
            force = damper.damping * (source["v"] - target["v"])
            forces[damper.source] -= force
            forces[damper.target] += force
        next_state: dict[str, dict[str, float]] = {}
        for mass in self.compiled.masses:
            velocity = self._state[mass.node_id]["v"] + forces[mass.node_id] / mass.mass * dt
            position = self._state[mass.node_id]["x"] + velocity * dt
            next_state[mass.node_id] = {"x": position, "v": velocity}
        self._state = next_state
        self.time += dt
        self.steps += 1
        return self.stats()

    def stats(self) -> dict[str, Any]:
        return {
            "time": self.time,
            "steps": self.steps,
            "masses": len(self.compiled.masses),
            "energy": self._energy(),
        }

    def _energy(self) -> float:
        energy = 0.0
        for mass in self.compiled.masses:
            state = self._state[mass.node_id]
            energy += 0.5 * mass.mass * state["v"] ** 2
        for spring in self.compiled.springs:
            extension = (
                self._state[spring.source]["x"]
                - self._state[spring.target]["x"]
                - spring.rest_length
            )
            energy += 0.5 * spring.stiffness * extension**2
        return energy

    def probes(self) -> dict[str, dict[str, float]]:
        return {
            node_id: {"position": state["x"], "velocity": state["v"]}
            for node_id, state in self._state.items()
        }

    def snapshot(self) -> dict[str, Any]:
        return {
            "version": "mechanical-runtime/1.0",
            "time": self.time,
            "steps": self.steps,
            "masses": {node_id: dict(state) for node_id, state in self._state.items()},
        }

    def restore(self, state: Any) -> None:
        if not isinstance(state, dict):
            return
        masses = state.get("masses")
        if isinstance(masses, dict):
            for node_id, values in masses.items():
                if node_id in self._state and isinstance(values, dict):
                    if "x" in values:
                        self._state[node_id]["x"] = float(values["x"])
                    if "v" in values:
                        self._state[node_id]["v"] = float(values["v"])
        if "time" in state:
            self.time = float(state["time"])
        if "steps" in state:
            self.steps = int(state["steps"])

    def capture_checkpoint(self) -> dict[str, Any]:
        return self.snapshot()

    def restore_checkpoint(self, state: Any) -> None:
        self.restore(state)

    def reset(self) -> None:
        self._state = {node_id: dict(values) for node_id, values in self._initial.items()}
        self.time = 0.0
        self.steps = 0

    def zero_time(self) -> None:
        self.time = 0.0

    def dispose(self) -> None:
        return None


def register(ctx: PluginContextV2) -> None:
    ctx.register_engine(
        EngineSpec(
            mode="mechanical_demo",
            label="机械演示引擎",
            description="最小质量-弹簧-阻尼显式 Euler 引擎（原生生命周期）。",
            factory=_MechanicalModel,
            node_kinds=("mass",),
            edge_kinds=("spring", "damper"),
            domain="mechanical",
            version="2.0",
        )
    )
    ctx.register_domain(
        DomainSpec(
            id="mechanical",
            label="机械域",
            description="平动机械系统（质量/弹簧/阻尼）的最小声明。",
            quantities=("force", "velocity"),
        )
    )
    ctx.register_port_type(
        PortTypeSpec(
            name="force",
            label="力",
            domain="mechanical",
            unit="N",
            dimension="M L T^-2",
            physical_quantity="force",
        )
    )
    ctx.register_port_type(
        PortTypeSpec(
            name="velocity",
            label="速度",
            domain="mechanical",
            unit="m/s",
            dimension="L T^-1",
            physical_quantity="velocity",
        )
    )
    ctx.register_component(
        ComponentSpec(
            kind="mass",
            label="质量",
            domain="mechanical",
            description="F = m * dv/dt",
            params=("m",),
            ports=("force", "velocity"),
            equation_provider="mechanical.newton_euler",
        )
    )
    ctx.register_component(
        ComponentSpec(
            kind="spring",
            label="弹簧",
            domain="mechanical",
            description="F = k * x",
            params=("k",),
            ports=("force", "velocity"),
            equation_provider="mechanical.newton_euler",
        )
    )
    ctx.register_component(
        ComponentSpec(
            kind="damper",
            label="阻尼",
            domain="mechanical",
            description="F = c * v",
            params=("c",),
            ports=("force", "velocity"),
            equation_provider="mechanical.newton_euler",
        )
    )
    ctx.register_equation_provider(
        EquationProviderSpec(
            name="mechanical.newton_euler",
            label="机械 Newton-Euler",
            description="机械域方程提供者声明；factory 省略，宿主可绑定具体实现。",
            modes=("mechanical",),
        )
    )
    ctx.register_solver(
        SolverSpec(
            kind="mechanical.explicit_euler",
            label="显式 Euler",
            description="一阶显式积分器声明；factory 省略，宿主可绑定具体实现。",
            linear=False,
        )
    )
