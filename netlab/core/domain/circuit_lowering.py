"""纯领域层电路拓扑降阶（Circuit Lowering）。

把包含模块封装、导线合并（Union-Find）、传统边元件与 R20 ``device + wire``
器件引脚连接的静态电路 Model 规范化为统一的 ``LoweredCircuit``，供：
- Compiler / EquationProvider
- Legacy CircuitEngine（逐步对齐）
共同消费，确保两套路径看到完全一致的节点、接地、元件端点与引脚映射。

本模块只依赖 ``domain`` 与 ``common``，绝不导入 ``compute``、``runtime`` 或 ``scene``。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .instances import FrozenMapping, deep_freeze, deep_thaw
from .ports import pins_for_device

#: 多引脚元件到 (a_pin, b_pin, pin->legacy_param_key) 的稳定映射。
LOWERING_PIN_BINDINGS: tuple[tuple[str, str, str, tuple[tuple[str, str], ...]], ...] = (
    ("opamp", "OUT", "V-", (("IN+", "vp"), ("IN-", "vn"))),
    ("comparator", "OUT", "V-", (("IN+", "vp"), ("IN-", "vn"))),
    ("vcvs", "OUT+", "OUT-", (("IN+", "control_source"), ("IN-", "control_target"))),
    ("vccs", "OUT+", "OUT-", (("IN+", "control_source"), ("IN-", "control_target"))),
    ("transformer", "P1", "P2", (("S1", "secondary_source"), ("S2", "secondary_target"))),
    ("coupling_inductor", "P1", "P2", (("S1", "secondary_source"), ("S2", "secondary_target"))),
    ("dflipflop", "Q+", "Q-", (("D", "d_node"), ("CLK", "clk_node"))),
    ("thyristor", "A", "K", (("G", "gate_node"),)),
    ("igbt", "C", "E", (("G", "gate_node"),)),
    ("jfet", "D", "S", (("G", "gate_node"),)),
    ("relay", "COIL1", "COIL2", (("COM", "com_node"), ("NO", "no_node"))),
    ("ne555", "OUT", "GND", (("VCC", "vcc_node"),)),
    ("ldo", "OUT", "GND", (("IN", "vin_node"),)),
    ("and_gate", "Y", "GND", (("A", "in_a"), ("B", "in_b"), ("VDD", "vdd_node"))),
    ("or_gate", "Y", "GND", (("A", "in_a"), ("B", "in_b"), ("VDD", "vdd_node"))),
    ("not_gate", "Y", "GND", (("A", "in_a"), ("VDD", "vdd_node"))),
    ("xor_gate", "Y", "GND", (("A", "in_a"), ("B", "in_b"), ("VDD", "vdd_node"))),
    ("npn", "C", "E", (("B", "base_node"),)),
    ("pnp", "C", "E", (("B", "base_node"),)),
    ("nmos", "D", "S", (("G", "gate_node"),)),
    ("pmos", "D", "S", (("G", "gate_node"),)),
)

_PIN_BINDING_MAP: dict[str, tuple[str, str, dict[str, str]]] = {
    kind: (a_pin, b_pin, dict(param_pairs))
    for kind, a_pin, b_pin, param_pairs in LOWERING_PIN_BINDINGS
}


@dataclass(frozen=True)
class LoweringDiagnostic:
    code: str
    message: str
    severity: str = "error"
    component: str = ""
    port: str = ""


@dataclass(frozen=True)
class LoweredNode:
    id: str
    name: str
    ground: bool = False


@dataclass(frozen=True)
class LoweredElement:
    id: str
    name: str
    kind: str
    a: str
    b: str
    params: FrozenMapping
    pins: FrozenMapping
    from_device: bool = False

    def param(self, key: str, default: Any = None) -> Any:
        return self.params.get(key, default)


@dataclass(frozen=True)
class LoweredCircuit:
    nodes: tuple[LoweredNode, ...]
    elements: tuple[LoweredElement, ...]
    ground_id: str
    net_root: FrozenMapping
    diagnostics: tuple[LoweringDiagnostic, ...] = ()
    incomplete_devices: tuple[str, ...] = ()
    implicit_grounds: tuple[tuple[str, str], ...] = ()


def _block_map(blocks: Sequence[Any]) -> dict[str, Mapping[str, Any]]:
    mapping: dict[str, Mapping[str, Any]] = {}
    for item in blocks or ():
        if isinstance(item, Mapping):
            bid = str(item.get("id") or "")
            if bid:
                mapping[bid] = item
    return mapping


def _expand_circuit_modules(
    nodes: Sequence[Any],
    edges: Sequence[Any],
    blocks: Sequence[Any],
) -> tuple[dict[str, Any], list[Any], list[tuple[str, str]], list[LoweringDiagnostic]]:
    """展开 ``kind='module'`` 电路块为平面节点、边与端口合并对。"""
    diagnostics: list[LoweringDiagnostic] = []
    block_defs = _block_map(blocks)
    all_nodes: dict[str, Any] = {node.id: node for node in nodes}
    all_edges: list[Any] = list(edges)
    merges: list[tuple[str, str]] = []

    module_nodes = [node for node in nodes if getattr(node, "kind", "") == "module"]
    if not module_nodes:
        return all_nodes, all_edges, merges, diagnostics

    from .instances import EdgeDesc, NodeDesc

    for mod_node in module_nodes:
        params = getattr(mod_node, "params", {}) or {}
        block_id = str(params.get("block_id") or "")
        block_def = block_defs.get(block_id)
        if block_def is None:
            diagnostics.append(
                LoweringDiagnostic(
                    code="missing_module_block",
                    message=f"电路模块 {mod_node.id!r} 缺少模块定义 {block_id!r}",
                    component=mod_node.id,
                )
            )
            continue
        inner_nodes = block_def.get("nodes") or []
        inner_edges = block_def.get("edges") or []
        prefix = f"__{mod_node.id}__"
        id_remap: dict[str, str] = {}
        for raw_node in inner_nodes:
            raw_id = str(raw_node.get("id") or "")
            new_id = prefix + raw_id
            id_remap[raw_id] = new_id
            all_nodes[new_id] = NodeDesc.from_payload(
                {**dict(raw_node), "id": new_id}
            )
        for raw_edge in inner_edges:
            raw_id = str(raw_edge.get("id") or "")
            src = id_remap.get(str(raw_edge.get("source") or ""), str(raw_edge.get("source") or ""))
            tgt = id_remap.get(str(raw_edge.get("target") or ""), str(raw_edge.get("target") or ""))
            all_edges.append(
                EdgeDesc.from_payload(
                    {
                        **dict(raw_edge),
                        "id": prefix + raw_id,
                        "source": src,
                        "target": tgt,
                    }
                )
            )
        port_nets: dict[str, str] = {}
        for port in block_def.get("ports") or []:
            if isinstance(port, Mapping):
                pname = str(port.get("name") or "")
                pnet = str(port.get("net") or "")
                if pname and pnet in id_remap:
                    port_nets[pname] = id_remap[pnet]
        for edge in edges:
            if not getattr(edge, "enabled", True) or getattr(edge, "kind", "") != "wire":
                continue
            if edge.source == mod_node.id and edge.source_pin in port_nets:
                merges.append((edge.target, port_nets[edge.source_pin]))
            elif edge.target == mod_node.id and edge.target_pin in port_nets:
                merges.append((edge.source, port_nets[edge.target_pin]))

    return all_nodes, all_edges, merges, diagnostics


def lower_circuit_model(
    nodes: Sequence[Any],
    edges: Sequence[Any],
    blocks: Sequence[Any] = (),
) -> LoweredCircuit:
    """将 ``Model.nodes / edges / blocks`` 规范化为统一电路拓扑。"""
    all_nodes, all_edges, merges, diagnostics = _expand_circuit_modules(nodes, edges, blocks)

    net_nodes = {
        node_id: node
        for node_id, node in all_nodes.items()
        if getattr(node, "kind", "") in ("node", "ground")
    }
    parent = {node_id: node_id for node_id in net_nodes}

    def find(node_id: str) -> str:
        root = node_id
        while parent[root] != root:
            root = parent[root]
        while parent[node_id] != root:
            parent[node_id], node_id = root, parent[node_id]
        return root

    def union(first: str, second: str) -> None:
        ra, rb = find(first), find(second)
        if ra != rb:
            parent[rb] = ra

    for first, second in merges:
        if first in net_nodes and second in net_nodes:
            union(first, second)

    for edge in all_edges:
        if not getattr(edge, "enabled", True) or getattr(edge, "kind", "") != "wire":
            continue
        if edge.source in net_nodes and edge.target in net_nodes:
            union(edge.source, edge.target)

    ground_ids = [
        node_id
        for node_id, node in net_nodes.items()
        if getattr(node, "kind", "") == "ground"
    ]
    if not ground_ids:
        diagnostics.append(
            LoweringDiagnostic(
                code="missing_ground",
                message="电路需要至少一个接地节点（把某个节点设为 ground）",
            )
        )
        return LoweredCircuit(
            nodes=(),
            elements=(),
            ground_id="",
            net_root=deep_freeze({}),
            diagnostics=tuple(diagnostics),
        )

    for other in ground_ids[1:]:
        union(ground_ids[0], other)
    ground_root = find(ground_ids[0])
    net_root = {node_id: find(node_id) for node_id in net_nodes}

    roots: dict[str, Any] = {}
    for node_id, node in net_nodes.items():
        roots.setdefault(net_root[node_id], node)

    elements: list[LoweredElement] = []
    used_roots: set[str] = {ground_root}
    incomplete_devices: list[str] = []
    implicit_grounds: list[tuple[str, str]] = []

    # 1) 传统边元件（非 wire）
    for edge in all_edges:
        if not getattr(edge, "enabled", True) or getattr(edge, "kind", "") == "wire":
            continue
        if edge.source not in net_root or edge.target not in net_root:
            diagnostics.append(
                LoweringDiagnostic(
                    code="missing_endpoint",
                    message=f"元件 {edge.id!r} 的端点不存在：{edge.source!r} -> {edge.target!r}",
                    component=edge.id,
                )
            )
            continue
        a = net_root[edge.source]
        b = net_root[edge.target]
        raw_params = deep_thaw(getattr(edge, "params", {}) or {})
        params = dict(raw_params) if isinstance(raw_params, Mapping) else {}
        # 把控制节点参数也映射到合并后的网络根 id
        for key in (
            "control_source",
            "control_target",
            "vp",
            "vn",
            "d_node",
            "clk_node",
            "base_node",
            "gate_node",
        ):
            val = params.get(key)
            if isinstance(val, str) and val in net_root:
                params[key] = net_root[val]
                used_roots.add(net_root[val])
        used_roots.update((a, b))
        elements.append(
            LoweredElement(
                id=edge.id,
                name=getattr(edge, "name", "") or edge.id,
                kind=str(getattr(edge, "kind", "")).lower(),
                a=a,
                b=b,
                params=deep_freeze(params),
                pins=deep_freeze({}),
                from_device=False,
            )
        )

    # 2) R20 器件节点 + wire 引脚连接
    for node in all_nodes.values():
        if getattr(node, "kind", "") != "device":
            continue
        raw_params = deep_thaw(getattr(node, "params", {}) or {})
        params = dict(raw_params) if isinstance(raw_params, Mapping) else {}
        kind = str(params.pop("element", "") or "").lower()
        if not kind:
            diagnostics.append(
                LoweringDiagnostic(
                    code="missing_device_element",
                    message=f"器件 {node.id!r} 缺少 params.element",
                    component=node.id,
                )
            )
            continue
        pins: dict[str, str] = {}
        duplicate_pin = False
        for edge in all_edges:
            if not getattr(edge, "enabled", True) or getattr(edge, "kind", "") != "wire":
                continue
            if edge.source == node.id:
                pin_name, target_net = str(edge.source_pin or ""), edge.target
            elif edge.target == node.id:
                pin_name, target_net = str(edge.target_pin or ""), edge.source
            else:
                continue
            if target_net not in net_root:
                continue
            if pin_name in pins:
                diagnostics.append(
                    LoweringDiagnostic(
                        code="duplicate_pin_wire",
                        message=f"器件 {node.id!r} 的引脚 {pin_name!r} 接了多条导线",
                        component=node.id,
                        port=pin_name,
                    )
                )
                duplicate_pin = True
                break
            pins[pin_name] = net_root[target_net]
        if duplicate_pin:
            continue

        try:
            pin_specs = pins_for_device(kind)
        except KeyError:
            diagnostics.append(
                LoweringDiagnostic(
                    code="unsupported_edge_kind",
                    message=f"未知器件类型 {kind!r}（{node.id}）",
                    component=node.id,
                )
            )
            continue

        missing = [
            spec.name
            for spec in pin_specs
            if spec.required and spec.name not in pins
        ]
        if missing and kind in ("vsource", "isource") and pins and len(missing) == 1:
            pins[missing[0]] = ground_root
            implicit_grounds.append((node.id, missing[0]))
            missing = []
        if missing:
            incomplete_devices.append(f"{node.id}: {', '.join(missing)}")
            continue

        if len(pin_specs) == 2:
            a = pins[pin_specs[0].name]
            b = pins[pin_specs[1].name]
        else:
            binding = _PIN_BINDING_MAP.get(kind)
            if binding is None:
                diagnostics.append(
                    LoweringDiagnostic(
                        code="unsupported_edge_kind",
                        message=f"器件 {kind!r} 缺少引脚绑定规则（{node.id}）",
                        component=node.id,
                    )
                )
                continue
            a_pin, b_pin, param_map = binding
            a = pins[a_pin]
            b = pins.get(b_pin, ground_root)
            for pin_name, param_key in param_map.items():
                if pin_name in pins and not params.get(param_key):
                    params[param_key] = pins[pin_name]

        used_roots.update((a, b))
        used_roots.update(pins.values())
        elements.append(
            LoweredElement(
                id=node.id,
                name=getattr(node, "name", "") or node.id,
                kind=kind,
                a=a,
                b=b,
                params=deep_freeze(params),
                pins=deep_freeze(pins),
                from_device=True,
            )
        )

    lowered_nodes = tuple(
        LoweredNode(
            id=root_id,
            name=getattr(record, "name", "") or root_id,
            ground=(root_id == ground_root),
        )
        for root_id, record in sorted(roots.items(), key=lambda item: item[0])
        if root_id in used_roots
    )
    return LoweredCircuit(
        nodes=lowered_nodes,
        elements=tuple(elements),
        ground_id=ground_root,
        net_root=deep_freeze(net_root),
        diagnostics=tuple(diagnostics),
        incomplete_devices=tuple(incomplete_devices),
        implicit_grounds=tuple(implicit_grounds),
    )
