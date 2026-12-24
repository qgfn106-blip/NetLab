// S5-22 画布几何与引脚定位（从 app.ts 原样迁出）
import type { NodeItem, EdgeItem, PortSpec, Pt, BezierRec } from './types.js';
import { state } from './state.js';
import { clamp, hashString } from '../app.utils.js';
import { NODE_RADIUS } from './constants.js';
import { isPinNode, devicePins } from './device_pins.js';
import { nodeById, selectedEdge, nodeDisplayData } from './model.js';
import { gbSymbolPinOffset, gbSymbolPins, gbSymbolWorldBBox } from './gb_symbols.js';

type GeometryActions = {
  distance: (ax: number, ay: number, bx: number, by: number) => number;
  circuitPinPath: (edge: EdgeItem, source: NodeItem, target: NodeItem) => Array<{ x: number; y: number }> | null;
  wirePathPoints: (edge: EdgeItem, source: Pt, target: Pt) => Array<{ x: number; y: number }>;
};
const geometryActions = {} as GeometryActions;
export function setGeometryActions(actions: GeometryActions): void {
  Object.assign(geometryActions, actions);
}
function distance(ax: number, ay: number, bx: number, by: number) { return geometryActions.distance(ax, ay, bx, by); }
function geometryCircuitPinPath(edge: EdgeItem, source: NodeItem, target: NodeItem) { return geometryActions.circuitPinPath(edge, source, target); }
function geometryWirePathPoints(edge: EdgeItem, source: Pt, target: Pt) { return geometryActions.wirePathPoints(edge, source, target); }

export function worldToScreen(point: { x: number; y: number }): { x: number; y: number } {
    return {
      x: state.view.x + point.x * state.view.k,
      y: state.view.y + point.y * state.view.k,
    };
  }

export function screenToWorld(x: number, y: number): { x: number; y: number } {
    return {
      x: (x - state.view.x) / state.view.k,
      y: (y - state.view.y) / state.view.k,
    };
  }

export function nodeDiameter(node: NodeItem) {
    if (
      state.scene?.mode === 'circuit'
      && state.ui?.symbol === 'gb'
      && node
      && (node.kind === 'node' || node.kind === 'ground')
      && (state.ui?.nodeStyle || 'circle') !== 'box'
    ) {
      return 24;
    }
    const raw = Number(node?.size?.w);
    if (Number.isFinite(raw) && raw > 0) return clamp(raw, 24, 200);
    return NODE_RADIUS * 2;
  }

export function nodeRect(node: NodeItem) {
    const k = state.view.k;
    if (isPinNode(node)) {
      return deviceRect(node);
    }
    const radius = (nodeDiameter(node) / 2) * k;
    const center = worldToScreen(node.position || { x: 0, y: 0 });
    return {
      x: center.x - radius,
      y: center.y - radius,
      w: radius * 2,
      h: radius * 2,
      r: radius,
      cx: center.x,
      cy: center.y,
      shape: 'circle',
    };
  }

  // ---- R20：器件节点（组件框 + 引脚） --------------------------------------
export function isModuleNode(node: NodeItem) {
    return state.scene?.mode === 'circuit' && node?.kind === 'module';
  }

export function devicePinGroups(node: NodeItem) {
    const pins = devicePins(node);
    const left: PortSpec[] = [];
    const right: PortSpec[] = [];
    const top: PortSpec[] = [];
    const bottom: PortSpec[] = [];
    if (pins.length === 2) {
      return { left: [pins[0]], right: [pins[1]], top: [], bottom: [] };
    }
    const half = Math.ceil(pins.length / 2);
    let passiveIndex = 0;
    pins.forEach((pin: PortSpec, index: number) => {
      if (pin.role === 'input') left.push(pin);
      else if (pin.role === 'output') right.push(pin);
      else if (pin.role === 'power') {
        // R21：正电源（V+/VCC/VDD）在上，负电源在下，贴近原理图画法。
        const name = String(pin.name || '');
        const positive = name.includes('+') || /VCC|VDD/i.test(name);
        (positive ? top : bottom).push(pin);
      } else if (pin.role === 'bidirectional') (index < half ? left : right).push(pin);
      else (passiveIndex++ % 2 === 0 ? left : right).push(pin);
    });
    return { left, right, top, bottom };
  }

// M1：器件旋转（node.data.rotation，度；正值在屏幕上顺时针）。
export function deviceRotation(node: NodeItem) {
    const raw = Number(node?.data?.rotation);
    return Number.isFinite(raw) ? raw : 0;
}

export type DeviceMirror = '' | 'x' | 'y' | 'xy';

/** 器件引脚镜像：data.mirror = x | y | xy。用户可在原理图编辑器里切换。 */
export function deviceMirror(node: NodeItem): DeviceMirror {
    const raw = String(node?.data?.mirror || '');
    return raw === 'x' || raw === 'y' || raw === 'xy' ? raw : '';
}

export function deviceWorldBBox(node: NodeItem) {
    if (node?.kind !== 'device') return null;
    if (state.scene?.mode !== 'circuit' || state.ui?.symbol !== 'gb') return null;
    return gbSymbolWorldBBox(String(node.params?.element || ''), deviceRotation(node));
}

export function effectiveGridStep(): number {
    const grid = Math.max(1, Number(state.ui?.grid) || 20);
    const rawSub = Number(state.ui?.gridSubdivisions);
    const subdivisions = Number.isFinite(rawSub) && rawSub >= 1 ? Math.min(20, Math.round(rawSub)) : 2;
    const step = grid / subdivisions;
    return Math.round(step * 1e6) / 1e6;
  }

export function snapToStep(value: number, step: number): number {
    const safeStep = Number.isFinite(step) && step > 0 ? step : 1;
    const snapped = Math.round(value / safeStep) * safeStep;
    const cleaned = Math.round(snapped * 1e6) / 1e6;
    return Object.is(cleaned, -0) ? 0 : cleaned;
  }

export function deviceWorldSize(node: NodeItem) {
    const bbox = deviceWorldBBox(node);
    if (bbox) return { w: bbox.w, h: bbox.h };
    const step = Math.max(5, effectiveGridStep());
    const evenStep = step * 2;
    const groups = devicePinGroups(node);
    const maxV = Math.max(groups.left.length, groups.right.length, 1);
    const maxH = Math.max(groups.top.length, groups.bottom.length, 1);
    const rawW = Math.max(Number(node?.size?.w) || 120, maxH * evenStep + evenStep);
    const rawH = Math.max(Number(node?.size?.h) || 0, Math.max(60, (maxV + 1) * evenStep));
    // 非 GB / Classic / Module / 其他模式器件尺寸按 2×细分步长取整，确保中心落格时边缘与引脚可对齐网格。
    const w = Math.ceil(rawW / evenStep) * evenStep;
    const h = Math.ceil(rawH / evenStep) * evenStep;
    return { w, h };
  }

export function deviceRect(node: NodeItem) {
    const k = state.view.k;
    const center = worldToScreen(node.position || { x: 0, y: 0 });
    const bbox = deviceWorldBBox(node);
    const w = (bbox ? bbox.w : deviceWorldSize(node).w) * k;
    const h = (bbox ? bbox.h : deviceWorldSize(node).h) * k;
    const x = bbox ? center.x + bbox.x * k : center.x - w / 2;
    const y = bbox ? center.y + bbox.y * k : center.y - h / 2;
    return {
      x,
      y,
      w,
      h,
      r: Math.min(w, h) / 2,
      cx: center.x,
      cy: center.y,
      shape: 'rect',
    };
  }

function devicePinLocalBase(node: NodeItem, pin: PortSpec) {
    if (node?.kind === 'device' && state.scene?.mode === 'circuit' && state.ui?.symbol === 'gb') {
      const offset = gbSymbolPinOffset(
        String(node.params?.element || ''),
        pin?.name,
        deviceRotation(node),
        deviceMirror(node),
      );
      if (offset) {
        const side = Math.abs(offset.dx) >= Math.abs(offset.dy)
          ? (offset.dx < 0 ? 'left' : 'right')
          : (offset.dy < 0 ? 'top' : 'bottom');
        return { x: offset.dx, y: offset.dy, side };
      }
    }
    const { w, h } = deviceWorldSize(node);
    const step = Math.max(5, effectiveGridStep());
    const groups = devicePinGroups(node);
    const leftIndex = groups.left.findIndex((item) => item.name === pin.name);
    if (leftIndex >= 0) {
      const rawY = -h / 2 + (leftIndex + 1) * h / (groups.left.length + 1);
      return { x: snapToStep(-w / 2, step), y: snapToStep(rawY, step), side: 'left' };
    }
    const rightIndex = groups.right.findIndex((item) => item.name === pin.name);
    if (rightIndex >= 0) {
      const rawY = -h / 2 + (rightIndex + 1) * h / (groups.right.length + 1);
      return { x: snapToStep(w / 2, step), y: snapToStep(rawY, step), side: 'right' };
    }
    const bottomIndex = groups.bottom.findIndex((item) => item.name === pin.name);
    if (bottomIndex >= 0) {
      const rawX = -w / 2 + (bottomIndex + 1) * w / (groups.bottom.length + 1);
      return { x: snapToStep(rawX, step), y: snapToStep(h / 2, step), side: 'bottom' };
    }
    const topIndex = groups.top.findIndex((item) => item.name === pin.name);
    if (topIndex >= 0) {
      const rawX = -w / 2 + (topIndex + 1) * w / (groups.top.length + 1);
      return { x: snapToStep(rawX, step), y: snapToStep(-h / 2, step), side: 'top' };
    }
    return { x: 0, y: 0, side: 'center' };
  }

export function devicePinLocal(node: NodeItem, pin: PortSpec) {
    const local = devicePinLocalBase(node, pin);
    const mirror = deviceMirror(node);
    if (!mirror) return local;
    // GB 符号的 devicePinLocalBase 已按「先镜像 → 再旋转」算出最终偏移，不可再翻转一次。
    if (node?.kind === 'device' && state.scene?.mode === 'circuit' && state.ui?.symbol === 'gb'
        && gbSymbolPinOffset(String(node.params?.element || ''), pin?.name, deviceRotation(node), mirror)) {
        return local;
    }
    let { x, y } = local;
    let side = local.side;
    if (mirror.includes('x')) { x = -x; if (side === 'left') side = 'right'; else if (side === 'right') side = 'left'; }
    if (mirror.includes('y')) { y = -y; if (side === 'top') side = 'bottom'; else if (side === 'bottom') side = 'top'; }
    return { x, y, side };
  }

export function devicePinWired(node: NodeItem, pinName: string) {
    return (state.scene?.edges || []).some((edge) => {
      if (edge.kind !== 'wire' || !edge.enabled) return false;
      if (edge.source === node.id && edge.source_pin === pinName) return true;
      return edge.target === node.id && edge.target_pin === pinName;
    });
  }

export function deviceSupplyLabel(node: NodeItem, pin: PortSpec) {
    // R21：V± 未接线时显示参数默认值，接线后只显示引脚名，避免“值/来源”混淆。
    const element = String(node?.params?.element || '');
    if (!['opamp', 'comparator'].includes(element)) return pin.name;
    if (pin.name !== 'V+' && pin.name !== 'V-') return pin.name;
    if (devicePinWired(node, pin.name)) return pin.name;
    const value = pin.name === 'V+' ? node.params!.vcc : node.params!.vee;
    if (!Number.isFinite(Number(value))) return pin.name;
    const text = `${Number(value).toPrecision(3)}V`;
    return `${pin.name} ${text}`;
  }

export function deviceMissingPins(node: NodeItem) {
    return devicePins(node)
      .filter((pin: PortSpec) => pin.required && !devicePinWired(node, pin.name))
      .map((pin: PortSpec) => pin.name);
  }

export function deviceImplicitGroundPin(node: NodeItem) {
    // R21/D43：两端电源只接一端时，空脚自动对地并画出接地标记。
    const element = String(node?.params?.element || '');
    if (!['vsource', 'isource'].includes(element)) return null;
    const missing = deviceMissingPins(node);
    return missing.length === 1 ? missing[0] : null;
  }

export function deviceInactive(node: NodeItem) {
    // 运行中“未参与求解”器件：缺必接引脚，但电源的单端自动接地不算。
    const implicit = deviceImplicitGroundPin(node);
    return deviceMissingPins(node).some((pin: string) => pin !== implicit);
  }

export function devicePinScreen(node: NodeItem, pinName: string) {
    const pin = devicePins(node).find((item: PortSpec) => item.name === pinName);
    if (!pin) return nodeCenterScreen(node);
    const rect = deviceRect(node);
    const local = devicePinLocal(node, pin);
    return { x: rect.cx + local.x * state.view.k, y: rect.cy + local.y * state.view.k };
  }

export function snapWorld(x: number, y: number, alt = false) {
    if (!state.ui?.snap || alt) return { x, y };
    const step = effectiveGridStep();
    return { x: snapToStep(x, step), y: snapToStep(y, step) };
}

function isOnGrid(value: number, step: number): boolean {
    const mod = Math.abs(value - Math.round(value / step) * step);
    return mod < 1e-4;
}

// 拖拽吸附：支持所有带引脚节点（circuit/classic/module 及其他模式），
// 使用细分网格步长，优先磁吸其它引脚/中心节点，再选择命中最多引脚落格的候选位置。
export function snapNodePosition(node: NodeItem, x: number, y: number, alt = false, movingIds?: Set<string>) {
    if (!state.ui?.snap || alt) return snapWorld(x, y, alt);
    const hasPins = node?.kind === 'device' || node?.kind === 'module' || isPinNode(node);
    if (!hasPins) return snapWorld(x, y, alt);
    const step = effectiveGridStep();
    // catalog 尚未加载时（或测试里）以 gb.json 的引脚表兜底，保证几何来源一致。
    const pinsFor = (item: NodeItem) => {
        const declared = devicePins(item);
        if (declared.length) return declared.map((pin) => devicePinLocal(item, pin));
        return (gbSymbolPins(String(item?.params?.element || '')) || []).map((pin) => devicePinLocal(item, { name: pin.name } as PortSpec));
    };
    const pins = pinsFor(node);
    if (!pins.length) return snapWorld(x, y, alt);
    const threshold = Math.max(4, step * 0.65);
    let magnet: { d: number; x: number; y: number } | null = null;
    const targets: Array<{ x: number; y: number }> = [];
    for (const other of state.scene?.nodes || []) {
        if (!other || other === node || (node.id && other.id === node.id) || movingIds?.has(other.id)) continue;
        const pos = other.position;
        if (!pos) continue;
        if (other.kind === 'device' || other.kind === 'module' || isPinNode(other)) {
            for (const local of pinsFor(other)) targets.push({ x: pos.x + local.x, y: pos.y + local.y });
        } else {
            targets.push({ x: pos.x, y: pos.y });
        }
    }
    for (const pin of pins) {
        const px = x + pin.x;
        const py = y + pin.y;
        for (const target of targets) {
            const d = Math.hypot(target.x - px, target.y - py);
            if (d <= threshold && (!magnet || d < magnet.d)) {
                magnet = { d, x: target.x - pin.x, y: target.y - pin.y };
            }
        }
    }
    if (magnet) return { x: Math.round(magnet.x * 1e6) / 1e6, y: Math.round(magnet.y * 1e6) / 1e6 };
    let best: { aligned: number; d: number; x: number; y: number } | null = null;
    for (const pin of pins) {
        const cx = snapToStep(x + pin.x, step) - pin.x;
        const cy = snapToStep(y + pin.y, step) - pin.y;
        let aligned = 0;
        for (const p of pins) {
            if (isOnGrid(cx + p.x, step) && isOnGrid(cy + p.y, step)) aligned += 1;
        }
        const d = Math.hypot(cx - x, cy - y);
        if (!best || aligned > best.aligned || (aligned === best.aligned && d < best.d)) {
            best = { aligned, d, x: cx, y: cy };
        }
    }
    return best
        ? { x: Math.round(best.x * 1e6) / 1e6, y: Math.round(best.y * 1e6) / 1e6 }
        : snapWorld(x, y, alt);
}

export function portOut(node: NodeItem) {
    const rect = nodeRect(node);
    return { x: rect.cx + rect.r, y: rect.cy };
  }

export function portIn(node: NodeItem) {
    const rect = nodeRect(node);
    return { x: rect.cx - rect.r, y: rect.cy };
  }

export function curveFor(edge: EdgeItem) {
    const source = nodeById(edge.source);
    const target = nodeById(edge.target);
    if (!source || !target) return null;
    const s = nodeRect(source);
    const t = nodeRect(target);
    if (edge.source === edge.target) {
      return {
        p0: { x: s.cx + s.r, y: s.cy - s.r * 0.22 },
        p1: { x: s.cx + s.r + 92, y: s.cy - s.r - 88 },
        p2: { x: s.cx - s.r - 92, y: s.cy - s.r - 88 },
        p3: { x: s.cx - s.r, y: s.cy - s.r * 0.22 },
      };
    }
    const dx = t.cx - s.cx;
    const dy = t.cy - s.cy;
    const length = Math.max(1.0, Math.hypot(dx, dy));
    const ux = dx / length;
    const uy = dy / length;
    const margin = clamp(5 * state.view.k, 3, 8);
    const start = { x: s.cx + ux * (s.r + margin), y: s.cy + uy * (s.r + margin) };
    const end = { x: t.cx - ux * (t.r + margin), y: t.cy - uy * (t.r + margin) };
    const normal = { x: -uy, y: ux };
    const direction = hashString(edge.id) % 2 === 0 ? 1 : -1;
    const bend = direction * Math.min(46, 10 + length * 0.07);
    return {
      p0: start,
      p1: {
        x: start.x + dx * 0.33 + normal.x * bend,
        y: start.y + dy * 0.33 + normal.y * bend,
      },
      p2: {
        x: start.x + dx * 0.67 + normal.x * bend,
        y: start.y + dy * 0.67 + normal.y * bend,
      },
      p3: end,
    };
  }

export function nodeCenterScreen(node: NodeItem) {
    const rect = nodeRect(node);
    return { x: rect.cx, y: rect.cy };
  }

export function anchorPoint(node: NodeItem, side: string, toward: Pt) {
    const rect = nodeRect(node);
    if (side === 'left') return { x: rect.cx - rect.r, y: rect.cy };
    if (side === 'right') return { x: rect.cx + rect.r, y: rect.cy };
    if (side === 'top') return { x: rect.cx, y: rect.cy - rect.r };
    if (side === 'bottom') return { x: rect.cx, y: rect.cy + rect.r };
    const dx = toward.x - rect.cx;
    const dy = toward.y - rect.cy;
    const length = Math.max(1, Math.hypot(dx, dy));
    return { x: rect.cx + (dx / length) * rect.r, y: rect.cy + (dy / length) * rect.r };
  }

export function edgeEndpointHit(point: { x: number; y: number }) {
    const edge = selectedEdge();
    if (!edge) return null;
    const points = edgePathPoints(edge);
    if (!points || points.length < 2) return null;
    const ends = [
      { end: 'source', p: points[0] },
      { end: 'target', p: points[points.length - 1] },
    ];
    for (const item of ends) {
      if (distance(point.x, point.y, item.p.x, item.p.y) <= 11) {
        return { id: edge.id, end: item.end };
      }
    }
    return null;
  }

export function waypointHitAt(point: { x: number; y: number }, includeUnselected = false) {
    const candidates = [];
    const selected = selectedEdge();
    if (selected && selected.route === 'manual') candidates.push(selected);
    if (includeUnselected) {
      for (const edge of state.scene?.edges || []) {
        if (edge.route !== 'manual' || edge === selected) continue;
        candidates.push(edge);
      }
    }
    for (const edge of candidates) {
      const waypoints = edge.waypoints || [];
      for (let index = 0; index < waypoints.length; index += 1) {
        const wx = Number(waypoints!![index].x) || 0;
        const wy = Number(waypoints!![index].y) || 0;
        const screen = {
          x: state.view.x + wx * state.view.k,
          y: state.view.y + wy * state.view.k,
        };
        if (Math.abs(point.x - screen.x) <= 11 && Math.abs(point.y - screen.y) <= 11) {
          return { edge, index, screen };
        }
      }
    }
    return null;
  }

export function anchorSideFor(node: NodeItem, screenPoint: Pt) {
    const rect = nodeRect(node);
    const radius = Math.max(rect.r, 1);
    const dx = (screenPoint.x - rect.cx) / radius;
    const dy = (screenPoint.y - rect.cy) / radius;
    if (Math.max(Math.abs(dx), Math.abs(dy)) > 1.9) return 'auto';
    if (Math.abs(dx) >= Math.abs(dy)) return dx >= 0 ? 'right' : 'left';
    return dy >= 0 ? 'bottom' : 'top';
  }

export function anchorScreenPoint(node: NodeItem, side: string) {
    const rect = nodeRect(node);
    const r = rect.r;
    if (side === 'left') return { x: rect.cx - r, y: rect.cy };
    if (side === 'right') return { x: rect.cx + r, y: rect.cy };
    if (side === 'top') return { x: rect.cx, y: rect.cy - r };
    if (side === 'bottom') return { x: rect.cx, y: rect.cy + r };
    return { x: rect.cx, y: rect.cy };
  }

export function edgePathPoints(edge: EdgeItem) {
    const source = nodeById(edge.source);
    const target = nodeById(edge.target);
    if (!source || !target) return null;
    const pinned = geometryCircuitPinPath(edge, source, target);
    if (pinned) return pinned;
    if (edge.kind === 'wire' && state.scene?.mode === 'circuit') {
      return geometryWirePathPoints(edge, source, target);
    }

    const sc = nodeCenterScreen(source);
    const tc = nodeCenterScreen(target);
    if (edge.source === edge.target) {
      const r = nodeRect(source).r;
      const curve = {
        p0: { x: sc.x + r, y: sc.y - r * 0.22 },
        p1: { x: sc.x + r + 92 * state.view.k, y: sc.y - r - 88 * state.view.k },
        p2: { x: sc.x - r - 92 * state.view.k, y: sc.y - r - 88 * state.view.k },
        p3: { x: sc.x - r, y: sc.y - r * 0.22 },
      };
      const points = [];
      for (let index = 0; index <= 20; index += 1) points.push(bezierPoint(curve, index / 20));
      return points;
    }
    const start = anchorPoint(source, edge.anchors?.source || 'auto', tc);
    const end = anchorPoint(target, edge.anchors?.target || 'auto', sc);
    let route = edge.route || 'auto';
    // 电路图默认按正交布线，贴近常规电路模拟软件的图纸风格。
    if (route === 'auto' && state.scene?.mode === 'circuit' && state.ui?.circuitOrthogonal !== false) route = 'orthogonal';
    if (route === 'straight') return [start, end];
    if (route === 'orthogonal') {
      if (Math.abs(end.x - start.x) >= Math.abs(end.y - start.y)) {
        const midX = (start.x + end.x) / 2;
        return [start, { x: midX, y: start.y }, { x: midX, y: end.y }, end];
      }
      const midY = (start.y + end.y) / 2;
      return [start, { x: start.x, y: midY }, { x: end.x, y: midY }, end];
    }
    if (route === 'manual' && Array.isArray(edge.waypoints) && edge.waypoints.length) {
      const points = [start];
      for (const item of edge.waypoints) points.push(worldToScreen((item as { x: number; y: number; })));
      points.push(end);
      return points;
    }
    // auto：沿锚点方向的平滑三次曲线
    const horizontal = Math.abs(end.x - start.x) >= Math.abs(end.y - start.y);
    const c1 = horizontal
      ? { x: start.x + (end.x - start.x) * 0.4, y: start.y }
      : { x: start.x, y: start.y + (end.y - start.y) * 0.4 };
    const c2 = horizontal
      ? { x: end.x - (end.x - start.x) * 0.4, y: end.y }
      : { x: end.x, y: end.y - (end.y - start.y) * 0.4 };
    const curve = { p0: start, p1: c1, p2: c2, p3: end };
    const points = [];
    for (let index = 0; index <= 24; index += 1) points.push(bezierPoint(curve, index / 24));
    return points;
  }

export function pathSegments(points: Array<{ x: number; y: number }>) {
    const segments = [];
    let total = 0;
    for (let index = 1; index < points.length; index += 1) {
      const a = points[index - 1];
      const b = points[index];
      const length = Math.hypot(b.x - a.x, b.y - a.y);
      if (length < 0.001) continue;
      segments.push({ a, b, length, start: total });
      total += length;
    }
    return { segments, total };
  }

export function pathPointAt(points: Array<{ x: number; y: number }>, t: number) {
    const { segments, total } = pathSegments(points);
    if (!segments.length) return points[0];
    let target = clamp(t, 0, 1) * total;
    for (const segment of segments) {
      if (target <= segment.length) {
        const r = segment.length ? target / segment.length : 0;
        return {
          x: segment.a.x + (segment.b.x - segment.a.x) * r,
          y: segment.a.y + (segment.b.y - segment.a.y) * r,
        };
      }
      target -= segment.length;
    }
    return segments[segments.length - 1].b;
  }

export function pathMidpoint(points: Array<{ x: number; y: number }>) {
    return pathPointAt(points, 0.5);
  }

export function pathEndAngle(points: Array<{ x: number; y: number }>) {
    const last = points[points.length - 1];
    const prev = points[points.length - 2] || last;
    return Math.atan2(last.y - prev.y, last.x - prev.x);
  }

export function distanceToPath(x: number, y: number, points: Array<{ x: number; y: number }>) {
    let best = Infinity;
    for (let index = 1; index < points.length; index += 1) {
      const a = points[index - 1];
      const b = points[index];
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      const lengthSq = dx * dx + dy * dy;
      let r = 0;
      if (lengthSq > 1e-6) r = clamp(((x - a.x) * dx + (y - a.y) * dy) / lengthSq, 0, 1);
      const px = a.x + dx * r;
      const py = a.y + dy * r;
      best = Math.min(best, Math.hypot(x - px, y - py));
    }
    return best;
  }

export function vectorForNode(node: NodeItem) {
    const data = nodeDisplayData(node);
    let vx = data.vx;
    let vy = data.vy;
    let source = 'velocity';
    if (typeof vx !== 'number' || !Number.isFinite(vx) || typeof vy !== 'number' || !Number.isFinite(vy)) {
      vx = data.x;
      vy = data.y;
      source = 'position';
    }
    if (typeof vx !== 'number' || !Number.isFinite(vx) || typeof vy !== 'number' || !Number.isFinite(vy)) {
      vx = data.x1;
      vy = data.x2;
      source = 'state';
    }
    if (typeof vx !== 'number' || !Number.isFinite(vx) || typeof vy !== 'number' || !Number.isFinite(vy)) {
      return null;
    }
    const magnitude = Math.hypot(vx, vy);
    if (!Number.isFinite(magnitude) || magnitude < 1.0e-9) return null;
    return { vx, vy, magnitude, source };
  }

export function bezierPoint(curve: BezierRec, t: number) {
    const mt = 1 - t;
    const a = mt * mt * mt;
    const b = 3 * mt * mt * t;
    const c = 3 * mt * t * t;
    const d = t * t * t;
    return {
      x: a * curve.p0.x + b * curve.p1.x + c * curve.p2.x + d * curve.p3.x,
      y: a * curve.p0.y + b * curve.p1.y + c * curve.p2.y + d * curve.p3.y,
    };
  }
