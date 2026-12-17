"""Independent numerical references for scientific validation.

This module is intentionally free of imports from the production solver,
compiler or compute layers. Every routine is either a closed-form analytic
solution or an independently written numpy implementation of the governing
equations (modified nodal analysis, MNA). Tests that compare a production
backend against these routines therefore check two independent implementations
rather than a code path against itself.
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np

Node = Mapping[str, Any]
Edge = Mapping[str, Any]


# ---------------------------------------------------------------------------
# Analytic time-domain solutions
# ---------------------------------------------------------------------------


def rc_step_lowpass(time: float, vin: float, resistance: float, capacitance: float) -> float:
    """Capacitor voltage of a series RC low-pass driven by a step vin."""
    tau = resistance * capacitance
    return vin * (1.0 - math.exp(-time / tau))


def rc_step_highpass(time: float, vin: float, resistance: float, capacitance: float) -> float:
    """Resistor voltage of a series RC high-pass driven by a step vin."""
    tau = resistance * capacitance
    return vin * math.exp(-time / tau)


def rl_step_current(time: float, vin: float, resistance: float, inductance: float) -> float:
    """Inductor current of a series RL circuit driven by a step vin."""
    tau = inductance / resistance
    return (vin / resistance) * (1.0 - math.exp(-time / tau))


def rl_step_inductor_voltage(
    time: float, vin: float, resistance: float, inductance: float
) -> float:
    """Inductor voltage of a series RL circuit driven by a step vin."""
    tau = inductance / resistance
    return vin * math.exp(-time / tau)


def _rlc_coefficients(
    resistance: float, inductance: float, capacitance: float
) -> tuple[float, float]:
    alpha = resistance / (2.0 * inductance)
    omega0 = 1.0 / math.sqrt(inductance * capacitance)
    return alpha, omega0


def rlc_series_step_voltage(
    time: float,
    vin: float,
    resistance: float,
    inductance: float,
    capacitance: float,
) -> float:
    """Capacitor voltage of a series RLC circuit driven by a step vin.

    Handles under-damped, critically damped and over-damped cases. Initial
    conditions are v_C(0) = 0 and i_L(0) = 0.
    """
    alpha, omega0 = _rlc_coefficients(resistance, inductance, capacitance)
    if alpha < omega0 - 1.0e-12:
        omega_d = math.sqrt(omega0 * omega0 - alpha * alpha)
        envelope = math.exp(-alpha * time)
        return vin * (
            1.0
            - envelope
            * (math.cos(omega_d * time) + (alpha / omega_d) * math.sin(omega_d * time))
        )
    if abs(alpha - omega0) <= 1.0e-12:
        return vin * (1.0 - math.exp(-alpha * time) * (1.0 + alpha * time))
    beta = math.sqrt(alpha * alpha - omega0 * omega0)
    root_1 = -alpha + beta
    root_2 = -alpha - beta
    return vin * (
        1.0
        - (root_2 * math.exp(root_1 * time) - root_1 * math.exp(root_2 * time))
        / (root_2 - root_1)
    )


def rlc_series_step_current(
    time: float,
    vin: float,
    resistance: float,
    inductance: float,
    capacitance: float,
) -> float:
    """Inductor current of a series RLC circuit driven by a step vin."""
    alpha, omega0 = _rlc_coefficients(resistance, inductance, capacitance)
    if alpha < omega0 - 1.0e-12:
        omega_d = math.sqrt(omega0 * omega0 - alpha * alpha)
        return (vin / (omega_d * inductance)) * math.exp(-alpha * time) * math.sin(
            omega_d * time
        )
    if abs(alpha - omega0) <= 1.0e-12:
        return (vin / inductance) * time * math.exp(-alpha * time)
    beta = math.sqrt(alpha * alpha - omega0 * omega0)
    root_1 = -alpha + beta
    root_2 = -alpha - beta
    return (vin / (inductance * (root_1 - root_2))) * (
        math.exp(root_1 * time) - math.exp(root_2 * time)
    )


# ---------------------------------------------------------------------------
# Analytic frequency responses
# ---------------------------------------------------------------------------


def rc_lowpass_transfer(frequency: float, resistance: float, capacitance: float) -> complex:
    """H(jw) = V_C / V_in for a series RC low-pass (output across C)."""
    omega = 2.0 * math.pi * frequency
    return 1.0 / (1.0 + 1j * omega * resistance * capacitance)


def rc_highpass_transfer(
    frequency: float, resistance: float, capacitance: float
) -> complex:
    """H(jw) = V_R / V_in for a series RC high-pass (output across R)."""
    omega = 2.0 * math.pi * frequency
    return (1j * omega * resistance * capacitance) / (
        1.0 + 1j * omega * resistance * capacitance
    )


def rl_lowpass_transfer(frequency: float, resistance: float, inductance: float) -> complex:
    """H(jw) = V_L / V_in for a series RL circuit (output across L)."""
    omega = 2.0 * math.pi * frequency
    return (1j * omega * inductance) / (resistance + 1j * omega * inductance)


def rlc_series_transfer(
    frequency: float,
    resistance: float,
    inductance: float,
    capacitance: float,
) -> complex:
    """H(jw) = V_C / V_in for a series RLC circuit (output across C)."""
    omega = 2.0 * math.pi * frequency
    return 1.0 / (
        1.0
        - omega * omega * inductance * capacitance
        + 1j * omega * resistance * capacitance
    )


# ---------------------------------------------------------------------------
# Independent MNA implementation
# ---------------------------------------------------------------------------


def waveform_value(edge: Edge, time: float) -> float:
    """Evaluate the source waveform carried by edge without production code."""
    params = edge.get("params") or {}
    kind = str(params.get("wave", "sine"))
    offset = float(params.get("offset", 0.0))
    amplitude = float(params.get("amplitude", 1.0))
    delay = float(params.get("delay", 0.0))
    if kind == "dc":
        return offset
    if time < delay:
        return offset
    local = time - delay
    if kind == "step":
        return offset + amplitude
    if kind == "ramp":
        return offset + amplitude * local
    frequency = float(params.get("frequency", 0.0))
    phase_deg = float(params.get("phase", 0.0))
    if kind == "sine":
        if frequency <= 0.0:
            return offset
        cycles = local * frequency + phase_deg / 360.0
        return offset + amplitude * math.sin(2.0 * math.pi * cycles)
    raise ValueError("unsupported reference waveform: " + repr(kind))


def _ground_ids(nodes: Sequence[Node]) -> set[str]:
    return {
        str(node["id"])
        for node in nodes
        if str(node.get("kind", "")).lower() == "ground"
    }


def _topology(nodes: Sequence[Node]) -> tuple[list[str], set[str]]:
    ground = _ground_ids(nodes)
    unknown = [str(node["id"]) for node in nodes if str(node["id"]) not in ground]
    return unknown, ground


def _branch_edges(edges: Sequence[Edge]) -> list[Edge]:
    return [
        edge
        for edge in edges
        if str(edge.get("kind", "")).lower() in ("vsource", "inductor")
    ]


def _stamp_conductance(
    matrix: np.ndarray, index: Mapping[str, int], first: str, second: str, value: float
) -> None:
    row = index.get(first)
    col = index.get(second)
    if row is not None:
        matrix[row, row] += value
    if col is not None:
        matrix[col, col] += value
    if row is not None and col is not None:
        matrix[row, col] -= value
        matrix[col, row] -= value


def _stamp_current(
    rhs: np.ndarray, index: Mapping[str, int], first: str, second: str, value: float
) -> None:
    row = index.get(first)
    col = index.get(second)
    if row is not None:
        rhs[row] -= value
    if col is not None:
        rhs[col] += value


def nodal_dc(nodes: Sequence[Node], edges: Sequence[Edge], *, time: float = 0.0) -> dict[str, Any]:
    """DC operating point by independent modified nodal analysis.

    Capacitors are open circuits; inductors are zero-volt branches (short
    circuits). Returns node voltages keyed by node id and branch currents
    keyed by edge id.
    """
    unknown, _ = _topology(nodes)
    index = {node_id: position for position, node_id in enumerate(unknown)}
    branches = _branch_edges(edges)
    size = len(unknown) + len(branches)
    matrix = np.zeros((size, size), dtype=float)
    rhs = np.zeros(size, dtype=float)
    branch_position = {
        str(edge["id"]): len(unknown) + offset for offset, edge in enumerate(branches)
    }

    for edge in edges:
        kind = str(edge.get("kind", "")).lower()
        first = str(edge.get("source", ""))
        second = str(edge.get("target", ""))
        params = edge.get("params") or {}
        if kind == "resistor":
            resistance = float(params.get("R", 0.0))
            if resistance <= 0.0:
                raise ValueError("reference resistor requires R > 0")
            _stamp_conductance(matrix, index, first, second, 1.0 / resistance)
        elif kind == "capacitor":
            continue
        elif kind == "isource":
            _stamp_current(rhs, index, first, second, waveform_value(edge, time))
        elif kind in ("vsource", "inductor"):
            row = branch_position[str(edge["id"])]
            left = index.get(first)
            right = index.get(second)
            if left is not None:
                matrix[left, row] += 1.0
                matrix[row, left] += 1.0
            if right is not None:
                matrix[right, row] -= 1.0
                matrix[row, right] -= 1.0
            rhs[row] = waveform_value(edge, time) if kind == "vsource" else 0.0
        else:
            raise ValueError("reference DC MNA does not support edge kind " + repr(kind))

    solution = np.linalg.solve(matrix, rhs) if size else np.zeros(0, dtype=float)
    voltages = {node_id: 0.0 for node_id in _ground_ids(nodes)}
    for node_id, position in index.items():
        voltages[node_id] = float(solution[position])
    currents = {
        edge_id: float(solution[position]) for edge_id, position in branch_position.items()
    }
    return {"node_voltages": voltages, "branch_currents": currents}


def _initial_conditions(
    edges: Sequence[Edge], initial_state: Mapping[str, float] | None
) -> dict[str, float]:
    state: dict[str, float] = {}
    for edge in edges:
        kind = str(edge.get("kind", "")).lower()
        params = edge.get("params") or {}
        if kind == "capacitor":
            state["v:" + str(edge["id"])] = float(params.get("v0", 0.0))
        elif kind == "inductor":
            state["i:" + str(edge["id"])] = float(params.get("initial", 0.0))
    if initial_state:
        state.update({str(key): float(value) for key, value in initial_state.items()})
    return state


def nodal_transient_backward_euler(
    nodes: Sequence[Node],
    edges: Sequence[Edge],
    *,
    dt: float,
    steps: int,
    initial_state: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    """Independent backward-Euler transient MNA for linear circuits.

    Supports resistor, capacitor, inductor, vsource and isource edges.
    Returns times (end-of-step times), node_voltages (list of dicts) and
    states (list of dicts with v:<edge id> / i:<edge id> keys).
    """
    if dt <= 0.0 or steps < 0:
        raise ValueError("reference transient requires dt > 0 and steps >= 0")
    unknown, ground = _topology(nodes)
    index = {node_id: position for position, node_id in enumerate(unknown)}
    branches = _branch_edges(edges)
    branch_position = {
        str(edge["id"]): len(unknown) + offset for offset, edge in enumerate(branches)
    }
    state = _initial_conditions(edges, initial_state)
    times: list[float] = []
    node_history: list[dict[str, float]] = []
    state_history: list[dict[str, float]] = []

    for step in range(1, steps + 1):
        time = step * dt
        size = len(unknown) + len(branches)
        matrix = np.zeros((size, size), dtype=float)
        rhs = np.zeros(size, dtype=float)
        for edge in edges:
            kind = str(edge.get("kind", "")).lower()
            first = str(edge.get("source", ""))
            second = str(edge.get("target", ""))
            params = edge.get("params") or {}
            if kind == "resistor":
                resistance = float(params.get("R", 0.0))
                if resistance <= 0.0:
                    raise ValueError("reference resistor requires R > 0")
                _stamp_conductance(matrix, index, first, second, 1.0 / resistance)
            elif kind == "capacitor":
                capacitance = float(params.get("C", 0.0))
                conductance = capacitance / dt
                _stamp_conductance(matrix, index, first, second, conductance)
                previous = float(state.get("v:" + str(edge["id"]), 0.0))
                _stamp_current(rhs, index, first, second, -conductance * previous)
            elif kind == "isource":
                _stamp_current(rhs, index, first, second, waveform_value(edge, time))
            elif kind in ("vsource", "inductor"):
                row = branch_position[str(edge["id"])]
                left = index.get(first)
                right = index.get(second)
                if left is not None:
                    matrix[left, row] += 1.0
                    matrix[row, left] += 1.0
                if right is not None:
                    matrix[right, row] -= 1.0
                    matrix[row, right] -= 1.0
                if kind == "vsource":
                    rhs[row] = waveform_value(edge, time)
                else:
                    inductance = float(params.get("L", 0.0))
                    ratio = inductance / dt
                    matrix[row, row] -= ratio
                    rhs[row] = -ratio * float(state.get("i:" + str(edge["id"]), 0.0))
            else:
                raise ValueError(
                    "reference transient MNA does not support edge kind " + repr(kind)
                )
        solution = np.linalg.solve(matrix, rhs) if size else np.zeros(0, dtype=float)
        voltages = {node_id: 0.0 for node_id in ground}
        for node_id, position in index.items():
            voltages[node_id] = float(solution[position])
        for edge in edges:
            kind = str(edge.get("kind", "")).lower()
            if kind == "capacitor":
                state["v:" + str(edge["id"])] = voltages[str(edge["source"])] - voltages[
                    str(edge["target"])
                ]
            elif kind == "inductor":
                state["i:" + str(edge["id"])] = float(
                    solution[branch_position[str(edge["id"])]]
                )
        times.append(time)
        node_history.append(voltages)
        state_history.append(dict(state))
    return {"times": times, "node_voltages": node_history, "states": state_history}


def nodal_ac(
    nodes: Sequence[Node],
    edges: Sequence[Edge],
    frequencies: Sequence[float],
    *,
    input_source: str,
    probes: Sequence[str] | None = None,
) -> dict[str, np.ndarray]:
    """Independent complex MNA sweep for linear R/L/C circuits.

    The selected independent voltage source is driven with 1 V (all other
    independent sources are killed), matching the usual AC small-signal
    convention. Returns a mapping from probe token to complex ndarray; probes
    may be node names or node ids.
    """
    unknown, _ = _topology(nodes)
    index = {node_id: position for position, node_id in enumerate(unknown)}
    branches = _branch_edges(edges)
    branch_position = {
        str(edge["id"]): len(unknown) + offset for offset, edge in enumerate(branches)
    }
    token_to_node: dict[str, str] = {}
    for node in nodes:
        node_id = str(node["id"])
        token_to_node[node_id] = node_id
        token_to_node[str(node.get("name", node_id))] = node_id
    if probes is None:
        selected = list(unknown)
        probe_tokens = list(unknown)
    else:
        probe_tokens = [str(token) for token in probes]
        selected = [token_to_node[token] for token in probe_tokens]

    results: dict[str, list[complex]] = {token: [] for token in probe_tokens}
    for frequency in frequencies:
        omega = 2.0 * math.pi * float(frequency)
        if omega <= 0.0:
            raise ValueError("AC frequencies must be positive")
        size = len(unknown) + len(branches)
        matrix = np.zeros((size, size), dtype=np.complex128)
        rhs = np.zeros(size, dtype=np.complex128)
        for edge in edges:
            kind = str(edge.get("kind", "")).lower()
            first = str(edge.get("source", ""))
            second = str(edge.get("target", ""))
            params = edge.get("params") or {}
            if kind == "resistor":
                _stamp_conductance(
                    matrix, index, first, second, 1.0 / float(params["R"])
                )
            elif kind == "capacitor":
                _stamp_conductance(
                    matrix,
                    index,
                    first,
                    second,
                    1j * omega * float(params.get("C", 0.0)),
                )
            elif kind == "inductor":
                row = branch_position[str(edge["id"])]
                left = index.get(first)
                right = index.get(second)
                if left is not None:
                    matrix[left, row] += 1.0
                    matrix[row, left] += 1.0
                if right is not None:
                    matrix[right, row] -= 1.0
                    matrix[row, right] -= 1.0
                matrix[row, row] -= 1j * omega * float(params.get("L", 0.0))
            elif kind == "vsource":
                row = branch_position[str(edge["id"])]
                left = index.get(first)
                right = index.get(second)
                if left is not None:
                    matrix[left, row] += 1.0
                    matrix[row, left] += 1.0
                if right is not None:
                    matrix[right, row] -= 1.0
                    matrix[row, right] -= 1.0
                name = str(edge.get("name", ""))
                rhs[row] = 1.0 if input_source in (name, str(edge["id"])) else 0.0
            elif kind == "isource":
                continue
            else:
                raise ValueError("reference AC MNA does not support edge kind " + repr(kind))
        solution = (
            np.linalg.solve(matrix, rhs)
            if size
            else np.zeros(0, dtype=np.complex128)
        )
        for token, node_id in zip(probe_tokens, selected):
            position = index.get(node_id)
            results[token].append(complex(solution[position]) if position is not None else 0j)
    return {
        token: np.asarray(values, dtype=np.complex128)
        for token, values in results.items()
    }


def equation_residual(
    matrix: Sequence[Sequence[float]],
    rhs: Sequence[float],
    variables: Sequence[str],
    values: Mapping[str, float],
) -> float:
    """Return max abs(A x - b) for a linear system and a named solution."""
    matrix_array = np.asarray(matrix, dtype=float)
    rhs_array = np.asarray(rhs, dtype=float)
    vector = np.asarray([float(values[name]) for name in variables], dtype=float)
    return float(np.max(np.abs(matrix_array @ vector - rhs_array))) if vector.size else 0.0


def opamp_ideal_inverting(vin: float, rin: float, rf: float) -> float:
    """Ideal inverting amplifier output voltage (virtual short, infinite gain)."""
    return -(rf / rin) * vin


def opamp_ideal_non_inverting(vin: float, rin: float, rf: float) -> float:
    """Ideal non-inverting amplifier output voltage (virtual short, infinite gain)."""
    return (1.0 + rf / rin) * vin


def diode_rectifier_small_signal_transfer(
    frequency: float,
    *,
    source_voltage: float = 5.0,
    resistance: float = 1000.0,
    capacitance: float = 1.0e-4,
    saturation_current: float = 1.0e-12,
    ideality: float = 1.0,
    temperature: float = 300.0,
) -> complex:
    """Small-signal output transfer of a biased diode + RC rectifier load.

    The DC operating point is solved independently from the Shockley diode
    equation ``I = Is * (exp(Vd / (n Vt)) - 1)`` with ``Id = Vout / R``.
    The AC response linearizes the diode at that point (conductance
    ``g = (Id + Is) / (n Vt)``) and solves the one-node linear network.
    """
    q = 1.602176634e-19
    k = 1.380649e-23
    vt = ideality * k * temperature / q
    # Solve f(Vd) = Is*(exp(Vd/vt)-1) - (Vs-Vd)/R = 0 by bisection.
    low = 0.0
    high = source_voltage
    for _ in range(200):
        mid = 0.5 * (low + high)
        current = saturation_current * (math.exp(mid / vt) - 1.0)
        residual = current - (source_voltage - mid) / resistance
        if residual > 0.0:
            high = mid
        else:
            low = mid
    vd = 0.5 * (low + high)
    diode_current = saturation_current * (math.exp(vd / vt) - 1.0)
    conductance = (diode_current + saturation_current) / vt
    omega = 2.0 * math.pi * frequency
    return complex(conductance, 0.0) / complex(
        conductance + 1.0 / resistance, omega * capacitance
    )


__all__ = [
    "diode_rectifier_small_signal_transfer",
    "equation_residual",
    "nodal_ac",
    "nodal_dc",
    "nodal_transient_backward_euler",
    "opamp_ideal_inverting",
    "opamp_ideal_non_inverting",
    "rc_highpass_transfer",
    "rc_lowpass_transfer",
    "rc_step_highpass",
    "rc_step_lowpass",
    "rl_lowpass_transfer",
    "rl_step_current",
    "rl_step_inductor_voltage",
    "rlc_series_step_current",
    "rlc_series_step_voltage",
    "rlc_series_transfer",
    "waveform_value",
]
