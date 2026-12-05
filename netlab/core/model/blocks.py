"""功能块（模块）系统：把一张网络封装成带输入/输出端口的功能节点。

模型
----
``BlockDef`` 是可复用定义：内部节点/连接 + ``module_input`` / ``module_output``
接口节点 + 端口描述。``BlockStore`` 保存定义并检测嵌套引用环。

实例化时在父场景创建：

* 一个 ``kind="block"`` 的功能节点；
* 每个端口一个 ``kind="module_input"`` / ``"module_output"`` 的端口节点；
* 块节点的 ``params.port_nodes`` 记录端口名 → 父场景端口节点 id；
* 引擎在块节点前后插入隐藏的 feed/emit 连接，保证拓扑顺序。

执行
----
父场景中输入端口节点先收到外部数据；块节点的 handler 把端口节点的数值注入
内部 ``module_input`` 接口节点，推进内部 ``Network``，再把 ``module_output``
的数据写回块节点；隐藏 emit 边复制到输出端口节点。每个实例拥有独立的
内部场景与 state，互不共享。
"""

from __future__ import annotations

import copy
import importlib
import math
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Iterable

from ..common.limits import (
    MAX_EDGES,
    MAX_NODES,
    ComputeError,
    ConflictError,
    LimitError,
    NotFoundError,
    ValidationError,
    check_id,
    check_name,
)
from ..common.fields import resolve_field

from ..domain.blockdefs import (  # noqa: F401  (re-export 兼容)
    MAX_BLOCK_DEFS,
    MAX_BLOCK_DEPTH,
    MAX_BLOCK_EDGES,
    MAX_BLOCK_NODES,
    MAX_BLOCK_PORTS,
    BlockDef,
    BlockStore,
    PortDef,
    validate_block_structure,
    _new_id,
    _now,
    _port_fields,
)

def iter_interface_nodes(nodes: list[dict[str, Any]]):
    """纯函数（M1 端口推导单一来源）：逐个产出「内部接口节点」视图。

    只做结构判定，不推导端口字段/默认值，调用方按各自需要派生。判定规则与历史
    上 derive_ports / BlockRuntime._build / block_validate._interface_ports 完全一致：
    kind ∈ {module_input, module_output} 且 params.role（缺省 "interface"）== "interface"。
    """
    for node in nodes:
        kind = node.get("kind")
        if kind not in ("module_input", "module_output"):
            continue
        params = node.get("params") or {}
        if str(params.get("role", "interface")) != "interface":
            continue
        yield {
            "node_id": str(node.get("id") or ""),
            "node_name": node.get("name"),
            "kind": kind,
            "params": params,
        }


def derive_ports(
    nodes: list[dict[str, Any]], edges: list[dict[str, Any]]
) -> list[PortDef]:
    """从内部接口节点推导端口（封装时使用）。"""
    del edges
    ports: list[PortDef] = []
    for view in iter_interface_nodes(nodes):
        params = view["params"]
        name = str(params.get("port_name") or view["node_name"] or "port")
        direction = "input" if view["kind"] == "module_input" else "output"
        fields = _port_fields(params.get("fields"))
        if not fields:
            fields = ["voltage"]
        ports.append(
            PortDef(
                name=name,
                direction=direction,
                fields=fields,
                dtype=str(params.get("dtype", "signal")),
                description=str(params.get("description", "")),
                default=float(params.get("default", 0.0) or 0.0),
            )
        )
    return ports


class BlockRuntime:
    """一个功能块实例的内部场景；每个实例独立 state。"""

    @classmethod
    def compile(
        cls,
        block: BlockDef,
        store: BlockStore,
        *,
        depth: int = 0,
        internal_sim: bool = False,
    ) -> "BlockRuntime":
        """统一构造入口（薄封装，M2）。

        仅为 compare_block_modes 与 scene_engines.create_runtime 提供单一入口；
        不改变 `__init__` 语义、不引入缓存或类级可变状态。
        """
        return cls(block, store, depth=depth, internal_sim=internal_sim)

    def __init__(
        self,
        block: BlockDef,
        store: BlockStore,
        *,
        depth: int = 0,
        internal_sim: bool = False,
    ) -> None:
        if depth > MAX_BLOCK_DEPTH:
            raise ComputeError(f"功能块嵌套超过 {MAX_BLOCK_DEPTH} 层，请检查模块引用")
        self.block = block
        self.store = store
        self.depth = depth
        self.internal_sim = bool(internal_sim)
        self._scene: Any = None
        self._input_nodes: dict[str, str] = {}
        self._output_nodes: dict[str, tuple[str, list[str]]] = {}
        self._behavior = None if self.internal_sim else self._behavior_spec()
        self._behavior_state: dict[str, Any] = {}
        self._behavior_time = 0.0
        if self._behavior is None:
            self._build()

    def _behavior_spec(self) -> dict[str, Any] | None:
        metadata = getattr(self.block, "metadata", None) or {}
        spec = metadata.get("behavior")
        return spec if isinstance(spec, dict) else None

    def _build(self) -> None:
        # 兼容期延迟获取编辑场景实现：BlockRuntime 只在实例化功能块时才需要它，
        # 模块层不应静态依赖 Scene，避免 model 内部形成场景-引擎环。
        Scene = importlib.import_module(".scene", __package__).Scene

        scene = Scene(self.block.mode)
        scene.blocks = self.store
        scene.block_depth = self.depth + 1
        scene.load_payload(
            {
                "mode": self.block.mode,
                "nodes": copy.deepcopy(self.block.nodes),
                "edges": copy.deepcopy(self.block.edges),
            }
        )
        scene.ensure_engine()
        self._scene = scene
        for view in iter_interface_nodes(self.block.nodes):
            params = view["params"]
            name = str(view["node_name"])
            port_name = str(params.get("port_name") or name)
            if view["kind"] == "module_input":
                self._input_nodes[port_name] = name
            else:
                fields = _port_fields(params.get("fields")) or ["voltage"]
                self._output_nodes[port_name] = (name, fields)
        missing = [
            port.name
            for port in self.block.ports
            if port.direction == "input" and port.name not in self._input_nodes
        ] + [
            port.name
            for port in self.block.ports
            if port.direction == "output" and port.name not in self._output_nodes
        ]
        if missing:
            raise ValidationError(
                "功能块端口没有对应的内部接口节点：" + "、".join(sorted(set(missing)))
            )

    @property
    def scene(self) -> "Scene":
        return self._scene

    def step(
        self, dt: float, inputs: dict[str, dict[str, Any]]
    ) -> dict[str, dict[str, Any]]:
        """推进内部网络一拍；返回 ``{端口名: {字段: 值}}``。

        每个端口单独返回，避免不同端口同名字段互相覆盖。所有跨实例数据
        都在这里做副本与标量过滤，内部 state 不会被父场景引用。
        """
        if self._scene is None:
            from .block_behavior import step as behavior_step

            self._behavior_time += float(dt)
            return behavior_step(self.block, self._behavior_state, dt, inputs)
        inner = self._scene
        # 1) 把父场景输入端口的数据注入内部接口节点（副本，避免跨实例共享）。
        #    未接线的输入按端口默认值补 0：实例刚拖入画布时不应让整网计算失败。
        defaults = {
            port.name: port for port in self.block.ports if port.direction == "input"
        }
        for port_name, node_name in self._input_nodes.items():
            record = next(
                (item for item in inner.nodes.values() if item.name == node_name),
                None,
            )
            if record is None:
                continue
            payload = dict(inputs.get(port_name) or {})
            port = defaults.get(port_name)
            if port is not None:
                for fld in port.fields or []:
                    if fld in payload:
                        continue
                    source_key = None
                    if len(port.fields or ()) == 1:
                        try:
                            source_key = resolve_field(
                                payload, fld, source=port_name, subject="模块端口"
                            )
                        except ComputeError:
                            source_key = None
                    if source_key is not None:
                        payload[fld] = payload[source_key]
                    else:
                        payload[fld] = float(port.default or 0.0)
            for key, value in payload.items():
                if isinstance(value, (int, float, bool, str)) and not isinstance(
                    value, complex
                ):
                    record.data[key] = copy.deepcopy(value)
        # 2) 推进内部网络。
        inner.step(dt)
        # 3) 读取输出接口节点；只复制 JSON 标量，避免嵌套对象跨实例泄漏。
        outputs: dict[str, dict[str, Any]] = {}
        for port_name, (node_name, fields) in self._output_nodes.items():
            record = next(
                (item for item in inner.nodes.values() if item.name == node_name),
                None,
            )
            if record is None:
                continue
            payload: dict[str, Any] = {}
            for key in fields:
                source_key = key
                if len(fields) == 1:
                    # 单字段标量端口：旧块常声明 voltage，而新节点写 value；
                    # 读取端自动落到实际数值字段，输出仍用声明字段名，保持端口契约。
                    try:
                        source_key = resolve_field(
                            record.data, key, source=port_name, subject="模块端口"
                        )
                    except ComputeError:
                        source_key = key
                value = record.data.get(source_key)
                if isinstance(value, bool) or (
                    isinstance(value, (int, float)) and math.isfinite(float(value))
                ):
                    payload[key] = (
                        float(value) if not isinstance(value, bool) else value
                    )
                elif isinstance(value, str):
                    payload[key] = value
            outputs[port_name] = payload
        return outputs

    def clone(self) -> "BlockRuntime":
        """返回状态独立的副本；多个 Runtime 共享 BlockStore 但不共享块状态。"""
        clone = type(self).compile(
            self.block,
            self.store,
            depth=self.depth,
            internal_sim=self.internal_sim,
        )
        clone._input_nodes = copy.deepcopy(self._input_nodes)
        clone._output_nodes = copy.deepcopy(self._output_nodes)
        clone._behavior = copy.deepcopy(self._behavior)
        clone._behavior_state = copy.deepcopy(self._behavior_state)
        clone._behavior_time = float(self._behavior_time)
        if self._scene is not None and clone._scene is not None:
            clone._scene.load_payload(
                self._scene.to_payload(include_state=True, include_all_blocks=True)
            )
            nested = getattr(self._scene, "block_instances", None) or {}
            if nested:
                clone._scene.block_instances = {
                    key: (
                        value.clone()
                        if callable(getattr(value, "clone", None))
                        else copy.deepcopy(value)
                    )
                    for key, value in nested.items()
                }
            clone._scene.clock.time = float(self._scene.clock.time)
        return clone

    def reset(self) -> None:
        if self._scene is None:
            self._behavior_state.clear()
            self._behavior_time = 0.0
        else:
            self._scene.reset()

    def capture_checkpoint(self) -> dict[str, Any]:
        """记录内部状态；父场景整步回滚/超时恢复时使用。"""
        if self._scene is None:
            return {
                "behavior": copy.deepcopy(self._behavior_state),
                "time": self._behavior_time,
            }
        return {"scene": self._scene.capture_checkpoint()}

    def restore_checkpoint(self, checkpoint: dict[str, Any] | None) -> None:
        if not checkpoint:
            return
        if self._scene is None:
            self._behavior_state = copy.deepcopy(checkpoint.get("behavior") or {})
            self._behavior_time = float(checkpoint.get("time") or 0.0)
        else:
            self._scene.restore_checkpoint(checkpoint.get("scene"))

    def stats(self) -> dict[str, Any]:
        engine = getattr(self._scene, "_engine", None)
        network = getattr(engine, "network", None)
        return {
            "block": self.block.id,
            "mode": self.block.mode,
            "nodes": len(self.block.nodes),
            "edges": len(self.block.edges),
            "depth": self.depth,
            "internal_sim": self.internal_sim,
            "behavior": self._behavior is not None,
            "time": float(
                self._behavior_time
                if self._scene is None
                else getattr(network, "time", 0.0)
            ),
        }


def _comparison_payload(port: PortDef, value: float) -> dict[str, Any]:
    field = port.fields[0] if port.fields else "voltage"
    return {field: float(value)}


def _comparison_inputs(block: BlockDef, step: int) -> dict[str, dict[str, Any]]:
    """为行为/结构对比生成一组有代表性的静态/时钟输入。"""
    payload: dict[str, dict[str, Any]] = {}
    for port in block.input_ports:
        default = port.default
        try:
            value = float(default) if default is not None else 0.0
        except (TypeError, ValueError):
            value = 0.0
        payload[port.name] = _comparison_payload(port, value)
    slug = str((block.metadata or {}).get("slug", ""))
    clock = 1.0 if step % 10 < 5 else 0.0

    def put(port: str, value: float) -> None:
        for candidate in block.input_ports:
            if candidate.name == port:
                payload[port] = _comparison_payload(candidate, value)
                return

    if slug in ("opamp", "comparator"):
        put("inp", 1.0)
        put("inn", 0.0)
    elif slug in ("dff", "counter4", "shift4"):
        put("clk", clock)
        if slug == "dff":
            put("d", 1.0)
        elif slug == "shift4":
            put("data", 1.0 if step < 10 else 0.0)
        else:
            put("rst", 0.0)
    elif slug == "timer555":
        put("vcc", 5.0)
        put("gnd", 0.0)
    elif slug == "ldo":
        put("vin", 3.3)
        put("gnd", 0.0)
    elif slug == "adc4":
        put("vin", 2.5)
        put("vref", 5.0)
    elif slug == "dac4":
        put("code", 7.0)
        put("vref", 5.0)
    return payload


def compare_block_modes(
    block: BlockDef,
    *,
    duration: float = 0.02,
    dt: float = 0.001,
    inputs: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """在行为快速模型与 structural 内部场景之间做一次短时对比。"""
    if not math.isfinite(duration) or duration <= 0:
        raise ValidationError("对比时长必须是正数")
    if not math.isfinite(dt) or dt <= 0:
        raise ValidationError("对比步长必须是正数")
    steps = max(1, min(5000, int(math.ceil(duration / dt))))
    if not block.output_ports:
        return {"ok": False, "block_id": block.id, "reason": "模块没有输出端口"}
    store = BlockStore()
    store.add(copy.deepcopy(block))
    try:
        behavior = BlockRuntime.compile(block, store, internal_sim=False)
        structural = BlockRuntime.compile(block, store, internal_sim=True)
    except Exception as exc:  # noqa: BLE001 - 对比接口需要把失败原因回给前端
        return {"ok": False, "block_id": block.id, "reason": str(exc)}

    output_port = block.output_ports[0].name
    out_field = (
        block.output_ports[0].fields[0] if block.output_ports[0].fields else "voltage"
    )
    times: list[float] = []
    behavior_values: list[float] = []
    structural_values: list[float] = []
    errors: list[float] = []
    for index in range(steps):
        step_inputs = inputs or _comparison_inputs(block, index)
        try:
            b_out = behavior.step(dt, step_inputs)
            s_out = structural.step(dt, step_inputs)
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "block_id": block.id,
                "name": block.name,
                "reason": str(exc),
                "step": index,
            }
        b_payload = b_out.get(output_port) or {}
        s_payload = s_out.get(output_port) or {}
        b_value = b_payload.get(out_field, b_payload.get("voltage", 0.0))
        s_value = s_payload.get(out_field, s_payload.get("voltage", 0.0))
        b_value = (
            float(b_value)
            if isinstance(b_value, (int, float)) and not isinstance(b_value, bool)
            else 0.0
        )
        s_value = (
            float(s_value)
            if isinstance(s_value, (int, float)) and not isinstance(s_value, bool)
            else 0.0
        )
        times.append(round(index * dt, 9))
        behavior_values.append(round(b_value, 9))
        structural_values.append(round(s_value, 9))
        errors.append(abs(b_value - s_value))

    max_abs_diff = max(errors) if errors else 0.0
    rms_diff = (
        math.sqrt(sum(value * value for value in errors) / len(errors))
        if errors
        else 0.0
    )
    return {
        "ok": True,
        "block_id": block.id,
        "name": block.name,
        "slug": str((block.metadata or {}).get("slug", "")),
        "output": output_port,
        "field": out_field,
        "duration": duration,
        "dt": dt,
        "steps": steps,
        "time": times,
        "behavior": behavior_values,
        "structural": structural_values,
        "max_abs_diff": round(max_abs_diff, 9),
        "rms_diff": round(rms_diff, 9),
        "note": "行为模型为理想化快速模型；结构模型为当前 signal 宏模型。",
    }


# ---- 封装与实例化 ----------------------------------------------------------
def _find_record(scene: "Scene", node_id: str):
    record = scene.nodes.get(node_id)
    if record is None:
        raise NotFoundError(f"节点 {node_id!r} 不存在")
    return record


def _method_output_field(kind: str, params: dict[str, Any] | None) -> list[str]:
    from ..compute.methods import prepare_method

    try:
        spec, _params, _method = prepare_method(kind, params or {})
    except Exception:
        return ["voltage"]
    outputs = list(spec.outputs or ())
    if not outputs:
        return ["voltage"]
    resolved: list[str] = []
    for item in outputs:
        if item in (params or {}):
            value = (params or {})[item]
            if isinstance(value, str):
                resolved.append(value)
                continue
        resolved.append(item)
    return resolved or ["voltage"]


def _node_port_fields(scene: "Scene", node_id: str, *, direction: str) -> list[str]:
    fields: list[str] = []
    for edge in scene.edges.values():
        if direction == "input" and edge.target == node_id and edge.enabled:
            fields.extend(_method_output_field(edge.kind, edge.params))
        if direction == "output" and edge.source == node_id and edge.enabled:
            # 输出端口需要源节点可供传递的字段；用方法输入字段近似。
            spec_params = edge.params or {}
            key = spec_params.get("input_key") or spec_params.get("input_x")
            if isinstance(key, str):
                fields.append(key)
    if not fields:
        fields = ["x", "y"] if scene.mode == "vector" else ["voltage"]
    result: list[str] = []
    for item in fields:
        if item not in result:
            result.append(item)
    return result[:8]


def build_block_from_scene(
    scene: "Scene",
    *,
    name: str,
    description: str = "",
    model: str = "behavioral",
) -> BlockDef:
    """把当前场景整体打包成新模块定义（不改动场景，用于「另存为副本」，D10）。"""
    inner_nodes: list[dict[str, Any]] = []
    for record in scene.nodes.values():
        payload = record.snapshot()
        payload.pop("state", None)
        payload.pop("inputs", None)
        inner_nodes.append(payload)
    inner_edges: list[dict[str, Any]] = []
    for edge in scene.edges.values():
        payload = edge.snapshot()
        payload.pop("state", None)
        inner_edges.append(payload)
    ports = derive_ports(inner_nodes, inner_edges)
    return BlockDef(
        id=_new_id(),
        name=name,
        mode=scene.mode,
        description=description
        or f"另存自场景 {scene.mode}（{len(inner_nodes)} 节点）",
        nodes=inner_nodes,
        edges=inner_edges,
        ports=ports,
        model=model,
        version=1,
    )


def encapsulate_nodes(
    scene: "Scene",
    node_ids: Iterable[str],
    *,
    name: str,
    description: str = "",
    include_position: bool = True,
    model: str = "behavioral",
) -> BlockDef:
    """把选中的节点/内部连接封装为 ``BlockDef``，并在父场景替换为功能节点。"""
    if scene.mode == "circuit":
        from ..compute.circuit_modules import encapsulate_circuit

        return encapsulate_circuit(
            scene,
            node_ids,
            name=name,
            description=description,
            model="structural" if model == "behavioral" else model,
        )
    selected = [check_id(item, "节点 id") for item in node_ids]
    if not selected:
        raise ValidationError("请选择至少一个节点")
    selected_set = set(selected)
    if len(selected_set) != len(selected):
        raise ValidationError("选中的节点 id 不能重复")
    if len(selected) > MAX_BLOCK_NODES:
        raise LimitError(f"一次最多封装 {MAX_BLOCK_NODES} 个节点")
    for node_id in selected:
        _find_record(scene, node_id)

    selected_nodes = [scene.nodes[node_id] for node_id in selected]
    # 选中集合里若包含功能块节点，它的端口节点也必须一起被选中，
    # 否则封装后的块节点会指向已被删除的父场景端口节点。
    for record in selected_nodes:
        if record.kind != "block":
            continue
        for key in ("input_nodes", "output_nodes"):
            mapping = record.params.get(key) or {}
            if not isinstance(mapping, dict):
                continue
            outside = [
                str(pid) for pid in mapping.values() if str(pid) not in selected_set
            ]
            if outside:
                raise ValidationError(
                    f"封装包含功能块节点 {record.name!r} 时，"
                    "必须同时选中它的端口节点"
                )
    boundary_in = [
        edge
        for edge in scene.edges.values()
        if edge.target in selected_set
        and edge.source not in selected_set
        and edge.enabled
    ]
    boundary_out = [
        edge
        for edge in scene.edges.values()
        if edge.source in selected_set
        and edge.target not in selected_set
        and edge.enabled
    ]
    if len(boundary_in) + len(boundary_out) > MAX_BLOCK_PORTS:
        raise LimitError(f"封装后的端口不能超过 {MAX_BLOCK_PORTS} 个")

    centroid_x = sum(node.position["x"] for node in selected_nodes) / len(
        selected_nodes
    )
    centroid_y = sum(node.position["y"] for node in selected_nodes) / len(
        selected_nodes
    )

    inner_nodes: list[dict[str, Any]] = []
    for record in selected_nodes:
        payload = record.snapshot()
        payload.pop("state", None)
        payload.pop("inputs", None)
        if include_position:
            payload["position"] = {
                "x": float(record.position["x"] - centroid_x),
                "y": float(record.position["y"] - centroid_y),
            }
        else:
            payload["position"] = {"x": 0.0, "y": 0.0}
        inner_nodes.append(payload)

    inner_edges: list[dict[str, Any]] = []
    internal_edges = [
        edge
        for edge in scene.edges.values()
        if edge.source in selected_set and edge.target in selected_set and edge.enabled
    ]
    for edge in internal_edges:
        payload = edge.snapshot()
        payload.pop("state", None)
        inner_edges.append(payload)

    ports: list[PortDef] = []
    interface_nodes: list[dict[str, Any]] = []
    used_names = {str(node.get("name")) for node in inner_nodes}
    used_ports: set[str] = set()

    def unique_port(base: str) -> str:
        candidate = base
        index = 2
        while candidate in used_ports:
            candidate = f"{base}{index}"
            index += 1
        used_ports.add(candidate)
        return candidate

    # 入边：父边改为外部源 → 输入端口（pass），内部接口 → 原目标（原方法）。
    for index, edge in enumerate(boundary_in, start=1):
        port_name = unique_port(f"in_{edge.name}"[:32])
        interface_name = f"__in_{index}_{edge.name}"[:32]
        while interface_name in used_names:
            interface_name = f"__in_{index}_{interface_name}"[:32]
        used_names.add(interface_name)
        interface_id = _new_id()
        fields = _method_output_field(edge.kind, edge.params)
        interface_nodes.append(
            {
                "id": interface_id,
                "name": interface_name,
                "kind": "module_input",
                "params": {
                    "role": "interface",
                    "port_name": port_name,
                    "fields": fields,
                    "dtype": "vector" if scene.mode == "vector" else "signal",
                    "default": 0.0,
                },
                "data": {},
                "position": {"x": -280.0, "y": float(index * 90)},
            }
        )
        inner_edges.append(
            {
                "id": _new_id(),
                "name": edge.name,
                "source": interface_id,
                "target": edge.target,
                "kind": edge.kind,
                "params": copy.deepcopy(edge.params),
                "delay": bool(edge.delay),
                "enabled": True,
            }
        )
        ports.append(
            PortDef(
                name=port_name,
                direction="input",
                fields=fields,
                dtype="vector" if scene.mode == "vector" else "signal",
            )
        )

    # 出边：内部源 → 输出接口（pass），父边改为输出端口 → 外部目标（原方法）。
    for index, edge in enumerate(boundary_out, start=1):
        port_name = unique_port(f"out_{edge.name}"[:32])
        interface_name = f"__out_{index}_{edge.name}"[:32]
        while interface_name in used_names:
            interface_name = f"__out_{index}_{interface_name}"[:32]
        used_names.add(interface_name)
        interface_id = _new_id()
        fields = _method_output_field(edge.kind, edge.params)
        interface_nodes.append(
            {
                "id": interface_id,
                "name": interface_name,
                "kind": "module_output",
                "params": {
                    "role": "interface",
                    "port_name": port_name,
                    "fields": fields,
                    "dtype": "vector" if scene.mode == "vector" else "signal",
                    "default": 0.0,
                },
                "data": {},
                "position": {"x": 280.0, "y": float(index * 90)},
            }
        )
        inner_edges.append(
            {
                "id": _new_id(),
                "name": f"__pass_{index}_{edge.name}"[:32],
                "source": edge.source,
                "target": interface_id,
                "kind": "pass",
                "params": {},
                "delay": False,
                "enabled": True,
            }
        )
        ports.append(
            PortDef(
                name=port_name,
                direction="output",
                fields=fields,
                dtype="vector" if scene.mode == "vector" else "signal",
            )
        )

    inner_nodes.extend(interface_nodes)
    # 先在内存里完成上限核算，再动父场景：任何超限都在修改前报错，
    # 避免封装中途失败留下"节点已删、功能块未建"的半成品状态。
    new_node_count = len(scene.nodes) - len(selected) + len(ports) + 1
    if new_node_count > MAX_NODES:
        raise LimitError(f"封装后节点数会超过上限 {MAX_NODES}")
    remaining_edges = len(scene.edges) - len(internal_edges)
    if remaining_edges > MAX_EDGES:
        raise LimitError(f"封装后连接数会超过上限 {MAX_EDGES}")
    block_id = _new_id()
    block = BlockDef(
        id=block_id,
        name=name,
        mode=scene.mode,
        description=description or f"封装自 {len(selected)} 个节点",
        nodes=inner_nodes,
        edges=inner_edges,
        ports=ports,
        model=model,
    )
    scene.blocks.add(block)

    # 记录父场景需要删除的边界边与内部边。
    remove_edge_ids = {
        edge.id
        for edge in scene.edges.values()
        if edge.source in selected_set or edge.target in selected_set
    }
    # 创建父场景端口节点与块节点。
    input_nodes: dict[str, str] = {}
    output_nodes: dict[str, str] = {}
    block_node = scene.add_node(
        name=scene.next_node_name(f"{name}_block"[:32]),
        kind="block",
        params={"block_id": block_id, "block_name": name},
        position={"x": centroid_x, "y": centroid_y},
    )
    for index, port in enumerate(block.input_ports, start=1):
        node = scene.add_node(
            name=scene.next_node_name(f"{port.name}"[:32]),
            kind="module_input",
            params={
                "role": "port",
                "port_name": port.name,
                "block_id": block_id,
                "fields": port.fields,
                "dtype": port.dtype,
                "default": port.default,
            },
            position={
                "x": centroid_x - 230.0,
                "y": centroid_y + (index - (len(block.input_ports) + 1) / 2) * 92,
            },
        )
        input_nodes[port.name] = node.id
    for index, port in enumerate(block.output_ports, start=1):
        node = scene.add_node(
            name=scene.next_node_name(f"{port.name}"[:32]),
            kind="module_output",
            params={
                "role": "port",
                "port_name": port.name,
                "block_id": block_id,
                "fields": port.fields,
                "dtype": port.dtype,
                "default": port.default,
            },
            position={
                "x": centroid_x + 230.0,
                "y": centroid_y + (index - (len(block.output_ports) + 1) / 2) * 92,
            },
        )
        output_nodes[port.name] = node.id
    scene.update_node(
        block_node.id,
        {
            "params": {
                "block_id": block_id,
                "block_name": name,
                "input_nodes": input_nodes,
                "output_nodes": output_nodes,
            }
        },
    )

    # 删除被封装节点与所有跨界/内部边。
    for edge_id in remove_edge_ids:
        scene.edges.pop(edge_id, None)
    for node_id in selected:
        scene.nodes.pop(node_id, None)

    # 父边：入边与出边。
    for index, edge in enumerate(boundary_in, start=1):
        port_name = block.input_ports[index - 1].name
        port_node_id = input_nodes[port_name]
        scene.add_edge(
            source=edge.source,
            target=port_node_id,
            kind="pass",
            name=scene.next_edge_name(f"feed_{edge.name}"[:32]),
            params={},
            delay=False,
            enabled=True,
        )
    for index, edge in enumerate(boundary_out, start=1):
        port_name = block.output_ports[index - 1].name
        port_node_id = output_nodes[port_name]
        scene.add_edge(
            source=port_node_id,
            target=edge.target,
            kind=edge.kind,
            name=scene.next_edge_name(edge.name),
            params=copy.deepcopy(edge.params),
            delay=bool(edge.delay),
            enabled=True,
        )
    scene._touch()
    return block


def instantiate_block(
    scene: "Scene",
    block_id: str,
    *,
    position: dict[str, float] | None = None,
    name_prefix: str | None = None,
) -> dict[str, Any]:
    block = scene.blocks.require(block_id)
    if block.mode == "circuit":
        from ..compute.circuit_modules import instantiate_circuit_block

        return instantiate_circuit_block(
            scene, block, position=position, name_prefix=name_prefix
        )
    center = position or {"x": 0.0, "y": 0.0}
    prefix = (
        check_name(name_prefix or block.name, "实例名称") if name_prefix else block.name
    )
    block_node = scene.add_node(
        name=scene.next_node_name(f"{prefix}_block"[:32]),
        kind="block",
        params={"block_id": block_id, "block_name": block.name},
        position=center,
    )
    input_nodes: dict[str, str] = {}
    output_nodes: dict[str, str] = {}
    for index, port in enumerate(block.input_ports, start=1):
        node = scene.add_node(
            name=scene.next_node_name(f"{block.name}_{port.name}"[:32]),
            kind="module_input",
            params={
                "role": "port",
                "port_name": port.name,
                "block_id": block_id,
                "fields": port.fields,
                "dtype": port.dtype,
                "default": port.default,
            },
            position={
                "x": center["x"] - 230.0,
                "y": center["y"] + (index - (len(block.input_ports) + 1) / 2) * 92,
            },
        )
        input_nodes[port.name] = node.id
    for index, port in enumerate(block.output_ports, start=1):
        node = scene.add_node(
            name=scene.next_node_name(f"{block.name}_{port.name}"[:32]),
            kind="module_output",
            params={
                "role": "port",
                "port_name": port.name,
                "block_id": block_id,
                "fields": port.fields,
                "dtype": port.dtype,
                "default": port.default,
            },
            position={
                "x": center["x"] + 230.0,
                "y": center["y"] + (index - (len(block.output_ports) + 1) / 2) * 92,
            },
        )
        output_nodes[port.name] = node.id
    scene.update_node(
        block_node.id,
        {
            "params": {
                "block_id": block_id,
                "block_name": block.name,
                "input_nodes": input_nodes,
                "output_nodes": output_nodes,
            }
        },
    )
    return {
        "block_node": block_node.id,
        "input_nodes": input_nodes,
        "output_nodes": output_nodes,
        "block": block.summary(),
    }
