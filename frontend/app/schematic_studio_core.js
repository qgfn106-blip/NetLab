import { state } from "./state.js";
import { gbSymbolPins, gbSymbolOffset } from "./gb_symbols.js";
import { normalisePoints, orthogonalPoints } from "./wire_route.js";
const DEFAULT_GRID = 20;
const DEFAULT_SUBDIVISIONS = 2;
const SVG_NS = "http://www.w3.org/2000/svg";
const STYLE_ID = "netlab-studio-v2-styles";
const FALLBACK_SYMBOLS = {
  resistor: {
    label: "\u7535\u963B R",
    prefix: "R",
    pins: [{ name: "1", x: -20, y: 0 }, { name: "2", x: 20, y: 0 }],
    svg: '<line x1="-20" y1="0" x2="-12" y2="0" stroke="currentColor" stroke-width="1.6"/><rect x="-12" y="-6" width="24" height="12" fill="none" stroke="currentColor" stroke-width="1.6"/><line x1="12" y1="0" x2="20" y2="0" stroke="currentColor" stroke-width="1.6"/>'
  },
  capacitor: {
    label: "\u7535\u5BB9 C",
    prefix: "C",
    pins: [{ name: "1", x: -20, y: 0 }, { name: "2", x: 20, y: 0 }],
    svg: '<line x1="-20" y1="0" x2="-4" y2="0" stroke="currentColor" stroke-width="1.6"/><line x1="-4" y1="-10" x2="-4" y2="10" stroke="currentColor" stroke-width="2"/><line x1="4" y1="-10" x2="4" y2="10" stroke="currentColor" stroke-width="2"/><line x1="4" y1="0" x2="20" y2="0" stroke="currentColor" stroke-width="1.6"/>'
  },
  inductor: {
    label: "\u7535\u611F L",
    prefix: "L",
    pins: [{ name: "1", x: -20, y: 0 }, { name: "2", x: 20, y: 0 }],
    svg: '<path d="M-20 0 H-12 A4 4 0 0 1 -4 0 A4 4 0 0 1 4 0 A4 4 0 0 1 12 0 H20" fill="none" stroke="currentColor" stroke-width="1.6"/>'
  },
  diode: {
    label: "\u4E8C\u6781\u7BA1 D",
    prefix: "D",
    pins: [{ name: "1", x: -20, y: 0 }, { name: "2", x: 20, y: 0 }],
    svg: '<line x1="-20" y1="0" x2="-6" y2="0" stroke="currentColor" stroke-width="1.6"/><polygon points="-6,-8 -6,8 8,0" fill="none" stroke="currentColor" stroke-width="1.6"/><line x1="8" y1="-8" x2="8" y2="8" stroke="currentColor" stroke-width="1.8"/><line x1="8" y1="0" x2="20" y2="0" stroke="currentColor" stroke-width="1.6"/>'
  },
  vsource: {
    label: "\u7535\u538B\u6E90 V",
    prefix: "V",
    pins: [{ name: "+", x: 0, y: 20 }, { name: "-", x: 0, y: -20 }],
    svg: '<line x1="0" y1="20" x2="0" y2="12" stroke="currentColor" stroke-width="1.6"/><circle cx="0" cy="0" r="12" fill="none" stroke="currentColor" stroke-width="1.6"/><line x1="0" y1="-12" x2="0" y2="-20" stroke="currentColor" stroke-width="1.6"/><text x="0" y="5" font-size="10" text-anchor="middle" fill="currentColor" transform="scale(1,-1)">+</text>'
  },
  isource: {
    label: "\u7535\u6D41\u6E90 I",
    prefix: "I",
    pins: [{ name: "+", x: 0, y: 20 }, { name: "-", x: 0, y: -20 }],
    svg: '<line x1="0" y1="20" x2="0" y2="12" stroke="currentColor" stroke-width="1.6"/><circle cx="0" cy="0" r="12" fill="none" stroke="currentColor" stroke-width="1.6"/><line x1="0" y1="-6" x2="0" y2="6" stroke="currentColor" stroke-width="1.4"/><polygon points="0,8 -3,2 3,2" fill="currentColor"/><line x1="0" y1="-12" x2="0" y2="-20" stroke="currentColor" stroke-width="1.6"/>'
  },
  opamp: {
    label: "\u8FD0\u653E U",
    prefix: "U",
    pins: [
      { name: "IN+", x: -20, y: 10 },
      { name: "IN-", x: -20, y: -10 },
      { name: "OUT", x: 20, y: 0 }
    ],
    svg: '<polygon points="-14,-16 -14,16 14,0" fill="none" stroke="currentColor" stroke-width="1.6"/><line x1="-20" y1="10" x2="-14" y2="10" stroke="currentColor" stroke-width="1.5"/><line x1="-20" y1="-10" x2="-14" y2="-10" stroke="currentColor" stroke-width="1.5"/><line x1="14" y1="0" x2="20" y2="0" stroke="currentColor" stroke-width="1.5"/>'
  },
  npn: {
    label: "\u4E09\u6781\u7BA1 Q",
    prefix: "Q",
    pins: [
      { name: "B", x: -20, y: 0 },
      { name: "C", x: 10, y: 20 },
      { name: "E", x: 10, y: -20 }
    ],
    svg: '<circle cx="0" cy="0" r="14" fill="none" stroke="currentColor" stroke-width="1.3"/><line x1="-20" y1="0" x2="-4" y2="0" stroke="currentColor" stroke-width="1.6"/><line x1="-4" y1="-9" x2="-4" y2="9" stroke="currentColor" stroke-width="2"/><line x1="-4" y1="5" x2="10" y2="14" stroke="currentColor" stroke-width="1.5"/><line x1="10" y1="14" x2="10" y2="20" stroke="currentColor" stroke-width="1.5"/><line x1="-4" y1="-5" x2="10" y2="-14" stroke="currentColor" stroke-width="1.5"/><line x1="10" y1="-14" x2="10" y2="-20" stroke="currentColor" stroke-width="1.5"/>'
  },
  switch: {
    label: "\u5F00\u5173 S",
    prefix: "S",
    pins: [{ name: "1", x: -20, y: 0 }, { name: "2", x: 20, y: 0 }],
    svg: '<line x1="-20" y1="0" x2="-8" y2="0" stroke="currentColor" stroke-width="1.6"/><circle cx="-8" cy="0" r="2.2" fill="none" stroke="currentColor" stroke-width="1.4"/><line x1="-6" y1="1" x2="7" y2="8" stroke="currentColor" stroke-width="1.6"/><circle cx="8" cy="0" r="2.2" fill="none" stroke="currentColor" stroke-width="1.4"/><line x1="8" y1="0" x2="20" y2="0" stroke="currentColor" stroke-width="1.6"/>'
  }
};
function effectiveGridStep(grid, subdivisions) {
  const safeGrid = Math.max(1, Number(grid) || DEFAULT_GRID);
  const safeSub = Math.max(1, Math.min(20, Math.round(Number(subdivisions) || DEFAULT_SUBDIVISIONS)));
  return Math.round(safeGrid / safeSub * 1e6) / 1e6;
}
function snap(v, step) {
  const safeStep = Number.isFinite(step) && step > 0 ? step : 1;
  const rounded = Math.round(v / safeStep) * safeStep;
  const cleaned = Math.round(rounded * 1e6) / 1e6;
  return Object.is(cleaned, -0) ? 0 : cleaned;
}
function uid(prefix) {
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
}
function escapeXml(text) {
  return String(text ?? "").replace(/[<>&"]/g, (ch) => ({ "<": "&lt;", ">": "&gt;", "&": "&amp;", '"': "&quot;" })[ch] || ch);
}
function isOnGrid(val, step) {
  return Math.abs(val - Math.round(val / step) * step) < 1e-4;
}
function rawPinsForKind(kind) {
  const gbPins = gbSymbolPins(kind);
  if (gbPins && gbPins.length) return gbPins.map((p) => ({ name: p.name, x: p.x, y: p.y }));
  const fb = lookupSymbolDef(kind);
  if (fb) return fb.pins.map((p) => ({ ...p }));
  return [{ name: "1", x: -20, y: 0 }, { name: "2", x: 20, y: 0 }];
}
function transformPinLocal(px, py, rotationDeg, mirror) {
  const mx = mirror.includes("x") ? -px : px;
  const my = mirror.includes("y") ? -py : py;
  return gbSymbolOffset(mx, my, rotationDeg);
}
function computeDevicePins(dev, grid = DEFAULT_GRID) {
  const gScale = gridPinScale(grid);
  return rawPinsForKind(dev.kind).map((p) => {
    const off = transformPinLocal(p.x * gScale, p.y * gScale, dev.rotation, dev.mirror);
    const len = Math.hypot(p.x, p.y) || 1;
    const norm = transformPinLocal(p.x / len, p.y / len, dev.rotation, dev.mirror);
    const nx = Math.abs(norm.x) >= Math.abs(norm.y) ? Math.sign(norm.x) : 0;
    const ny = Math.abs(norm.x) >= Math.abs(norm.y) ? 0 : Math.sign(norm.y);
    return {
      name: p.name,
      x: Math.round((dev.x + off.x) * 1e6) / 1e6,
      y: Math.round((dev.y + off.y) * 1e6) / 1e6,
      nx,
      ny
    };
  });
}
function snapDeviceByBestPin(dev, rawX, rawY, step, snapEnabled, grid = DEFAULT_GRID) {
  if (!snapEnabled) return { x: rawX, y: rawY };
  const rawPins = rawPinsForKind(dev.kind);
  if (!rawPins.length) return { x: snap(rawX, step), y: snap(rawY, step) };
  const gScale = gridPinScale(grid);
  const offsets = rawPins.map((p) => transformPinLocal(p.x * gScale, p.y * gScale, dev.rotation, dev.mirror));
  let best = null;
  for (const off of offsets) {
    const cx = snap(rawX + off.x, step) - off.x;
    const cy = snap(rawY + off.y, step) - off.y;
    let aligned = 0;
    for (const o of offsets) {
      if (isOnGrid(cx + o.x, step) && isOnGrid(cy + o.y, step)) aligned += 1;
    }
    const d = Math.hypot(cx - rawX, cy - rawY);
    if (!best || aligned > best.aligned || aligned === best.aligned && d < best.d) {
      best = { aligned, d, x: cx, y: cy };
    }
  }
  return best ? { x: Math.round(best.x * 1e6) / 1e6, y: Math.round(best.y * 1e6) / 1e6 } : { x: snap(rawX, step), y: snap(rawY, step) };
}
function formatDeviceValue(params) {
  if (!params) return "";
  const pairs = [["R", "\u03A9"], ["C", "F"], ["L", "H"], ["V", "V"], ["I", "A"]];
  const out = [];
  for (const [k, unit] of pairs) {
    const v = Number(params[k]);
    if (Number.isFinite(v)) out.push(`${Number(v.toPrecision(4))}${unit}`);
  }
  return out.join(" / ");
}
function routeWithStubs(a, na, b, nb, step) {
  const s1 = { x: snap(a.x + na.x * step, step), y: snap(a.y + na.y * step, step) };
  const s2 = { x: snap(b.x + nb.x * step, step), y: snap(b.y + nb.y * step, step) };
  const mid = orthogonalPoints(s1, s2);
  return normalisePoints([a, s1, ...mid.slice(1, -1), s2, b], false);
}
function importDocFromCurrentScene(grid = DEFAULT_GRID, subdivisions = DEFAULT_SUBDIVISIONS) {
  const scene = state.scene;
  const safeGrid = Math.max(1, Number(grid) || DEFAULT_GRID);
  const safeSub = Math.max(1, Math.min(20, Math.round(Number(subdivisions) || DEFAULT_SUBDIVISIONS)));
  const step = effectiveGridStep(safeGrid, safeSub);
  const mapScale = Math.max(0.25, Math.min(2.5, Number(state.prefs?.mapScale) || 1));
  const normScale = mapScale;
  const devices = [];
  const junctions = [];
  const nodePosMap = /* @__PURE__ */ new Map();
  for (const node of scene?.nodes || []) {
    const pos = node.position || { x: 0, y: 0 };
    const snappedNode = { x: snap(pos.x * normScale, step), y: snap(pos.y * normScale, step) };
    nodePosMap.set(node.id, snappedNode);
    if (node.kind === "node" || node.kind === "ground") {
      junctions.push({
        id: node.id,
        name: String(node.name || node.id),
        x: snappedNode.x,
        y: snappedNode.y,
        kind: node.kind === "ground" ? "ground" : "junction"
      });
      continue;
    }
    if (node.kind !== "device") continue;
    const rawMirror = String(node.data?.mirror || "");
    const mirror = rawMirror === "x" || rawMirror === "y" || rawMirror === "xy" ? rawMirror : "";
    const dev = {
      id: node.id,
      kind: String(node.params?.element || ""),
      name: String(node.name || node.id),
      value: formatDeviceValue(node.params),
      x: pos.x * normScale,
      y: pos.y * normScale,
      rotation: Number(node.data?.rotation) || 0,
      mirror,
      pins: [],
      labelOffset: { x: 0, y: -26 },
      valueOffset: { x: 0, y: 28 }
    };
    const snapped = snapDeviceByBestPin(dev, dev.x, dev.y, step, true, safeGrid);
    dev.x = snapped.x;
    dev.y = snapped.y;
    dev.pins = computeDevicePins(dev, safeGrid);
    devices.push(dev);
  }
  const findEndpoint = (nodeId, pinName) => {
    const dev = devices.find((d) => d.id === nodeId);
    if (dev) {
      const pin = dev.pins.find((p) => p.name === pinName) || dev.pins[0];
      if (pin) return { pt: { x: pin.x, y: pin.y }, n: { x: pin.nx, y: pin.ny } };
      return { pt: { x: dev.x, y: dev.y }, n: { x: 1, y: 0 } };
    }
    const jn = junctions.find((j) => j.id === nodeId);
    if (jn) return { pt: { x: jn.x, y: jn.y }, n: { x: 0, y: 0 } };
    const np = nodePosMap.get(nodeId) || { x: 0, y: 0 };
    return { pt: np, n: { x: 0, y: 0 } };
  };
  const wires = [];
  for (const edge of scene?.edges || []) {
    if (edge.kind !== "wire") continue;
    const a = findEndpoint(edge.source, String(edge.source_pin || ""));
    const b = findEndpoint(edge.target, String(edge.target_pin || ""));
    wires.push({
      id: edge.id,
      fromNodeId: edge.source,
      fromPin: String(edge.source_pin || ""),
      toNodeId: edge.target,
      toPin: String(edge.target_pin || ""),
      points: routeWithStubs(a.pt, a.n, b.pt, b.n, step),
      manual: false
    });
  }
  return {
    schema: "netlab-studio-doc/1",
    grid: safeGrid,
    subdivisions: safeSub,
    snapEnabled: true,
    showGrid: true,
    junctions,
    layers: [
      { id: "frame", name: "\u56FE\u6846\u4E0E\u7F51\u683C", visible: true, locked: true },
      { id: "wires", name: "\u5BFC\u7EBF", visible: true, locked: false },
      { id: "symbols", name: "\u5143\u4EF6\u7B26\u53F7", visible: true, locked: false },
      { id: "labels", name: "\u4F4D\u53F7\u4E0E\u53C2\u6570", visible: true, locked: false },
      { id: "annotations", name: "\u81EA\u7531\u6587\u5B57\u6807\u6CE8", visible: true, locked: false }
    ],
    devices,
    wires,
    texts: []
  };
}
function ensureStudioStyles() {
  if (typeof document === "undefined" || !document.head || document.getElementById(STYLE_ID)) return;
  const style = document.createElement("style");
  style.id = STYLE_ID;
  style.textContent = `
    .schematic-studio-modal { width: min(1280px, 95vw); max-width: 96vw; padding: 14px 16px; border-radius: 12px; }
    .schematic-studio { display: flex; flex-direction: column; gap: 10px; position: relative; font-family: system-ui, -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif; color: #111827; }
    .studio-header { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
    .studio-header h3 { margin: 0; font-size: 16px; font-weight: 600; }
    .studio-badge { font-size: 12px; padding: 2px 8px; border-radius: 999px; background: #ecfdf5; color: #047857; border: 1px solid #a7f3d0; }
    .studio-toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; padding: 6px 8px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; }
    .studio-tool-group { display: inline-flex; align-items: center; gap: 4px; padding-right: 8px; margin-right: 2px; border-right: 1px solid #e2e8f0; }
    .studio-tool-group:last-child { border-right: none; padding-right: 0; }
    .studio-toolbar .btn { padding: 4px 8px; font-size: 12px; line-height: 1.3; border-radius: 6px; border: 1px solid #cbd5e1; background: #fff; color: #1e293b; cursor: pointer; }
    .studio-toolbar .btn:hover { background: #f1f5f9; }
    .studio-toolbar .btn.active { background: #2563eb; border-color: #1d4ed8; color: #fff; }
    .studio-toolbar .btn.primary { background: #2563eb; border-color: #1d4ed8; color: #fff; }
    .studio-toolbar .btn.danger { color: #b91c1c; border-color: #fecaca; }
    .studio-toolbar select.studio-select { padding: 3px 6px; font-size: 12px; border-radius: 6px; border: 1px solid #cbd5e1; background: #fff; }
    .schematic-studio-body { display: grid; grid-template-columns: 1fr 252px; gap: 10px; min-height: 58vh; }
    .schematic-studio-canvas { position: relative; border: 1px solid #cbd5e1; border-radius: 8px; overflow: hidden; background: #ffffff; height: 64vh; min-height: 420px; }
    .studio-svg-stage { width: 100%; height: 100%; display: block; touch-action: none; user-select: none; -webkit-user-select: none; }
    .schematic-studio-panel { display: flex; flex-direction: column; gap: 10px; padding: 10px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; overflow-y: auto; max-height: 64vh; }
    .schematic-studio-panel h4 { margin: 0 0 6px; font-size: 12px; font-weight: 600; color: #334155; }
    .studio-layer-row { display: flex; align-items: center; gap: 6px; font-size: 12px; padding: 2px 0; }
    .studio-lock-lbl { margin-left: auto; font-size: 11px; color: #64748b; }
    .studio-palette-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 5px; }
    .studio-palette-btn { padding: 4px 6px; font-size: 12px; border: 1px solid #cbd5e1; border-radius: 6px; background: #fff; cursor: pointer; text-align: left; }
    .studio-palette-btn:hover { border-color: #2563eb; background: #eff6ff; color: #1d4ed8; }
    .studio-input { width: 100%; box-sizing: border-box; padding: 5px 8px; font-size: 12px; border: 1px solid #cbd5e1; border-radius: 6px; background: #fff; }
    .studio-inspector { font-size: 12px; background: #fff; border: 1px solid #e2e8f0; border-radius: 6px; padding: 8px; display: flex; flex-direction: column; gap: 6px; }
    .studio-status-bar { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 5px 10px; font-size: 12px; color: #475569; background: #f1f5f9; border: 1px solid #e2e8f0; border-radius: 6px; }
    .studio-status { margin: 0; font-size: 11px; color: #64748b; line-height: 1.4; }
    .studio-context-menu { position: fixed; z-index: 10000; min-width: 176px; background: #fff; border: 1px solid #cbd5e1; border-radius: 8px; box-shadow: 0 10px 28px rgba(15,23,42,0.16); padding: 4px; display: flex; flex-direction: column; }
    .studio-ctx-item { display: flex; align-items: center; justify-content: space-between; gap: 12px; width: 100%; padding: 6px 10px; border: none; background: transparent; font-size: 12px; color: #1e293b; text-align: left; border-radius: 5px; cursor: pointer; }
    .studio-ctx-item:hover { background: #eff6ff; color: #1d4ed8; }
    .studio-ctx-item.danger { color: #b91c1c; }
    .studio-ctx-item.danger:hover { background: #fef2f2; }
    .studio-ctx-sep { height: 1px; background: #e2e8f0; margin: 4px 2px; }
    .studio-ctx-title { padding: 4px 10px; font-size: 11px; color: #64748b; font-weight: 600; }
  `;
  document.head.appendChild(style);
}
const UNIVERSAL_CATEGORY_LABELS = {
  circuit: "\u7535\u8DEF\u56FE",
  flow: "\u6D41\u7A0B\u56FE",
  control: "\u63A7\u5236\u7F51\u7EDC",
  block: "\u65B9\u6846\u56FE",
  nn: "\u795E\u7ECF\u7F51\u7EDC"
};
const UNIVERSAL_SYMBOLS = {
  // 流程图
  flow_start: {
    category: "flow",
    label: "\u5F00\u59CB/\u7ED3\u675F",
    prefix: "S",
    pins: [{ name: "in", x: -20, y: 0 }, { name: "out", x: 20, y: 0 }],
    svg: '<rect x="-18" y="-10" width="36" height="20" rx="10" fill="none" stroke="currentColor" stroke-width="1.6"/>'
  },
  flow_process: {
    category: "flow",
    label: "\u5904\u7406\u6B65\u9AA4",
    prefix: "P",
    pins: [{ name: "in", x: -20, y: 0 }, { name: "out", x: 20, y: 0 }, { name: "t", x: 0, y: -20 }, { name: "b", x: 0, y: 20 }],
    svg: '<rect x="-18" y="-12" width="36" height="24" rx="3" fill="none" stroke="currentColor" stroke-width="1.6"/>'
  },
  flow_decision: {
    category: "flow",
    label: "\u5224\u65AD\u5206\u652F",
    prefix: "IF",
    pins: [{ name: "in", x: -20, y: 0 }, { name: "yes", x: 20, y: 0 }, { name: "no", x: 0, y: 20 }],
    svg: '<polygon points="0,-16 18,0 0,16 -18,0" fill="none" stroke="currentColor" stroke-width="1.6"/>'
  },
  flow_io: {
    category: "flow",
    label: "\u8F93\u5165/\u8F93\u51FA",
    prefix: "IO",
    pins: [{ name: "in", x: -20, y: 0 }, { name: "out", x: 20, y: 0 }],
    svg: '<polygon points="-14,-11 20,-11 14,11 -20,11" fill="none" stroke="currentColor" stroke-width="1.6"/>'
  },
  flow_sub: {
    category: "flow",
    label: "\u5B50\u6D41\u7A0B",
    prefix: "SUB",
    pins: [{ name: "in", x: -20, y: 0 }, { name: "out", x: 20, y: 0 }],
    svg: '<rect x="-18" y="-12" width="36" height="24" fill="none" stroke="currentColor" stroke-width="1.6"/><line x1="-13" y1="-12" x2="-13" y2="12" stroke="currentColor" stroke-width="1.2"/><line x1="13" y1="-12" x2="13" y2="12" stroke="currentColor" stroke-width="1.2"/>'
  },
  flow_data: {
    category: "flow",
    label: "\u6570\u636E\u5B58\u50A8",
    prefix: "DB",
    pins: [{ name: "in", x: -20, y: 0 }, { name: "out", x: 20, y: 0 }],
    svg: '<ellipse cx="0" cy="-9" rx="14" ry="4" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M-14 -9 V9 A14 4 0 0 0 14 9 V-9" fill="none" stroke="currentColor" stroke-width="1.5"/>'
  },
  // 控制网络
  ctrl_sum: {
    category: "control",
    label: "\u6C42\u548C\u70B9 \xB1",
    prefix: "SUM",
    pins: [{ name: "in1", x: -20, y: 0 }, { name: "in2", x: 0, y: 20 }, { name: "out", x: 20, y: 0 }],
    svg: '<circle cx="0" cy="0" r="12" fill="none" stroke="currentColor" stroke-width="1.6"/><line x1="-8" y1="-8" x2="8" y2="8" stroke="currentColor" stroke-width="1.2"/><line x1="8" y1="-8" x2="-8" y2="8" stroke="currentColor" stroke-width="1.2"/>'
  },
  ctrl_gain: {
    category: "control",
    label: "\u6BD4\u4F8B K",
    prefix: "K",
    pins: [{ name: "in", x: -20, y: 0 }, { name: "out", x: 20, y: 0 }],
    svg: '<polygon points="-14,-13 -14,13 16,0" fill="none" stroke="currentColor" stroke-width="1.6"/><text x="-4" y="4" font-size="9" text-anchor="middle" fill="currentColor">K</text>'
  },
  ctrl_integrator: {
    category: "control",
    label: "\u79EF\u5206 1/s",
    prefix: "INT",
    pins: [{ name: "in", x: -20, y: 0 }, { name: "out", x: 20, y: 0 }],
    svg: '<rect x="-18" y="-12" width="36" height="24" rx="2" fill="none" stroke="currentColor" stroke-width="1.6"/><text x="0" y="4" font-size="10" text-anchor="middle" fill="currentColor">1/s</text>'
  },
  ctrl_tf: {
    category: "control",
    label: "\u4F20\u9012\u51FD\u6570 G(s)",
    prefix: "G",
    pins: [{ name: "in", x: -20, y: 0 }, { name: "out", x: 20, y: 0 }],
    svg: '<rect x="-18" y="-13" width="36" height="26" rx="2" fill="none" stroke="currentColor" stroke-width="1.6"/><text x="0" y="4" font-size="9" text-anchor="middle" fill="currentColor">G(s)</text>'
  },
  ctrl_pid: {
    category: "control",
    label: "PID \u63A7\u5236\u5668",
    prefix: "PID",
    pins: [{ name: "in", x: -20, y: 0 }, { name: "out", x: 20, y: 0 }],
    svg: '<rect x="-18" y="-13" width="36" height="26" rx="2" fill="none" stroke="currentColor" stroke-width="1.6"/><text x="0" y="4" font-size="9" text-anchor="middle" fill="currentColor">PID</text>'
  },
  ctrl_sat: {
    category: "control",
    label: "\u9650\u5E45\u9971\u548C",
    prefix: "SAT",
    pins: [{ name: "in", x: -20, y: 0 }, { name: "out", x: 20, y: 0 }],
    svg: '<rect x="-16" y="-13" width="32" height="26" fill="none" stroke="currentColor" stroke-width="1.5"/><polyline points="-12,7 -5,7 5,-7 12,-7" fill="none" stroke="currentColor" stroke-width="1.5"/>'
  },
  ctrl_delay: {
    category: "control",
    label: "\u65F6\u6EDE e\u207B\u02E2\u1D40",
    prefix: "DLY",
    pins: [{ name: "in", x: -20, y: 0 }, { name: "out", x: 20, y: 0 }],
    svg: '<rect x="-18" y="-12" width="36" height="24" rx="2" fill="none" stroke="currentColor" stroke-width="1.6"/><text x="0" y="4" font-size="9" text-anchor="middle" fill="currentColor">e\u207B\u02E2\u1D40</text>'
  },
  ctrl_step: {
    category: "control",
    label: "\u9636\u8DC3\u8F93\u5165",
    prefix: "STP",
    pins: [{ name: "out", x: 20, y: 0 }],
    svg: '<rect x="-16" y="-12" width="32" height="24" fill="none" stroke="currentColor" stroke-width="1.5"/><polyline points="-12,6 -2,6 -2,-6 12,-6" fill="none" stroke="currentColor" stroke-width="1.5"/>'
  },
  // 方框图
  blk_module: {
    category: "block",
    label: "\u529F\u80FD\u65B9\u6846",
    prefix: "M",
    pins: [{ name: "in1", x: -20, y: 0 }, { name: "out1", x: 20, y: 0 }, { name: "top", x: 0, y: -20 }, { name: "bot", x: 0, y: 20 }],
    svg: '<rect x="-18" y="-14" width="36" height="28" rx="4" fill="none" stroke="currentColor" stroke-width="1.7"/>'
  },
  blk_bus: {
    category: "block",
    label: "\u603B\u7EBF\u6C47\u6D41",
    prefix: "BUS",
    pins: [{ name: "p1", x: -20, y: -10 }, { name: "p2", x: -20, y: 10 }, { name: "out", x: 20, y: 0 }],
    svg: '<line x1="-6" y1="-16" x2="-6" y2="16" stroke="currentColor" stroke-width="3.2"/><line x1="-20" y1="-10" x2="-6" y2="-10" stroke="currentColor" stroke-width="1.4"/><line x1="-20" y1="10" x2="-6" y2="10" stroke="currentColor" stroke-width="1.4"/><line x1="-6" y1="0" x2="20" y2="0" stroke="currentColor" stroke-width="2"/>'
  },
  blk_interface: {
    category: "block",
    label: "\u7CFB\u7EDF\u63A5\u53E3",
    prefix: "IF",
    pins: [{ name: "in", x: -20, y: 0 }, { name: "out", x: 20, y: 0 }],
    svg: '<polygon points="-18,-10 10,-10 18,0 10,10 -18,10" fill="none" stroke="currentColor" stroke-width="1.6"/>'
  },
  blk_mux: {
    category: "block",
    label: "\u591A\u8DEF\u590D\u7528",
    prefix: "MUX",
    pins: [{ name: "a", x: -20, y: -10 }, { name: "b", x: -20, y: 10 }, { name: "out", x: 20, y: 0 }],
    svg: '<polygon points="-10,-16 10,-8 10,8 -10,16" fill="none" stroke="currentColor" stroke-width="1.6"/>'
  },
  blk_demux: {
    category: "block",
    label: "\u89E3\u590D\u7528\u5668",
    prefix: "DMX",
    pins: [{ name: "in", x: -20, y: 0 }, { name: "a", x: 20, y: -10 }, { name: "b", x: 20, y: 10 }],
    svg: '<polygon points="-10,-8 10,-16 10,16 -10,8" fill="none" stroke="currentColor" stroke-width="1.6"/>'
  },
  blk_sensor: {
    category: "block",
    label: "\u4F20\u611F\u5668",
    prefix: "SEN",
    pins: [{ name: "in", x: -20, y: 0 }, { name: "out", x: 20, y: 0 }],
    svg: '<circle cx="0" cy="0" r="12" fill="none" stroke="currentColor" stroke-width="1.6"/><text x="0" y="4" font-size="9" text-anchor="middle" fill="currentColor">S</text>'
  },
  // 神经网络
  nn_input: {
    category: "nn",
    label: "\u8F93\u5165\u5C42 Input",
    prefix: "IN",
    pins: [{ name: "out", x: 20, y: 0 }],
    svg: '<rect x="-16" y="-14" width="32" height="28" rx="6" fill="none" stroke="currentColor" stroke-width="1.6"/><text x="0" y="4" font-size="8.5" text-anchor="middle" fill="currentColor">IN</text>'
  },
  nn_dense: {
    category: "nn",
    label: "\u5168\u8FDE\u63A5 Dense",
    prefix: "FC",
    pins: [{ name: "in", x: -20, y: 0 }, { name: "out", x: 20, y: 0 }],
    svg: '<rect x="-18" y="-14" width="36" height="28" rx="3" fill="none" stroke="currentColor" stroke-width="1.6"/><text x="0" y="4" font-size="8.5" text-anchor="middle" fill="currentColor">FC</text>'
  },
  nn_conv: {
    category: "nn",
    label: "\u5377\u79EF Conv2D",
    prefix: "CV",
    pins: [{ name: "in", x: -20, y: 0 }, { name: "out", x: 20, y: 0 }],
    svg: '<rect x="-18" y="-12" width="32" height="22" fill="none" stroke="currentColor" stroke-width="1.4"/><rect x="-14" y="-8" width="32" height="22" fill="none" stroke="currentColor" stroke-width="1.4"/><text x="2" y="6" font-size="7.5" text-anchor="middle" fill="currentColor">Conv</text>'
  },
  nn_pool: {
    category: "nn",
    label: "\u6C60\u5316 Pool",
    prefix: "PL",
    pins: [{ name: "in", x: -20, y: 0 }, { name: "out", x: 20, y: 0 }],
    svg: '<polygon points="-16,-12 16,-8 16,8 -16,12" fill="none" stroke="currentColor" stroke-width="1.6"/><text x="0" y="4" font-size="8" text-anchor="middle" fill="currentColor">Pool</text>'
  },
  nn_act: {
    category: "nn",
    label: "\u6FC0\u6D3B ReLU/\u03C3",
    prefix: "ACT",
    pins: [{ name: "in", x: -20, y: 0 }, { name: "out", x: 20, y: 0 }],
    svg: '<rect x="-16" y="-12" width="32" height="24" rx="4" fill="none" stroke="currentColor" stroke-width="1.5"/><polyline points="-11,6 -1,6 9,-6" fill="none" stroke="currentColor" stroke-width="1.6"/>'
  },
  nn_norm: {
    category: "nn",
    label: "\u5F52\u4E00\u5316 Norm",
    prefix: "LN",
    pins: [{ name: "in", x: -20, y: 0 }, { name: "out", x: 20, y: 0 }],
    svg: '<rect x="-16" y="-12" width="32" height="24" rx="3" fill="none" stroke="currentColor" stroke-width="1.5"/><text x="0" y="4" font-size="8.5" text-anchor="middle" fill="currentColor">Norm</text>'
  },
  nn_attn: {
    category: "nn",
    label: "\u6CE8\u610F\u529B Attn",
    prefix: "ATT",
    pins: [{ name: "q", x: -20, y: -10 }, { name: "k", x: -20, y: 0 }, { name: "v", x: -20, y: 10 }, { name: "out", x: 20, y: 0 }],
    svg: '<rect x="-18" y="-14" width="36" height="28" rx="4" fill="none" stroke="currentColor" stroke-width="1.6"/><text x="0" y="4" font-size="8" text-anchor="middle" fill="currentColor">Attn</text>'
  },
  nn_output: {
    category: "nn",
    label: "\u8F93\u51FA\u5C42 Out",
    prefix: "OUT",
    pins: [{ name: "in", x: -20, y: 0 }],
    svg: '<rect x="-16" y="-14" width="32" height="28" rx="6" fill="none" stroke="currentColor" stroke-width="1.8"/><text x="0" y="4" font-size="8.5" text-anchor="middle" fill="currentColor">OUT</text>'
  }
};
function lookupSymbolDef(kind) {
  return UNIVERSAL_SYMBOLS[kind] || FALLBACK_SYMBOLS[kind];
}
function gridPinScale(grid) {
  const safe = Math.max(5, Number(grid) || DEFAULT_GRID);
  return Math.round(safe / DEFAULT_GRID * 1e4) / 1e4;
}
function projectPointToSegment(p, a, b) {
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const len2 = dx * dx + dy * dy;
  if (len2 < 1e-9) return { pt: { x: a.x, y: a.y }, dist: Math.hypot(p.x - a.x, p.y - a.y), t: 0 };
  const t = Math.max(0.05, Math.min(0.95, ((p.x - a.x) * dx + (p.y - a.y) * dy) / len2));
  const pt = { x: a.x + t * dx, y: a.y + t * dy };
  return { pt, dist: Math.hypot(p.x - pt.x, p.y - pt.y), t };
}
const STUDIO_WORKSPACE_KEY = "netlab.studio.workspace.v2";
function saveStudioWorkspace(store) {
  try {
    localStorage.setItem(STUDIO_WORKSPACE_KEY, JSON.stringify(store));
  } catch (_err) {
  }
}
function loadStudioWorkspace() {
  try {
    const raw = localStorage.getItem(STUDIO_WORKSPACE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (!parsed || !Array.isArray(parsed.tabs) || !parsed.tabs.length) return null;
    return parsed;
  } catch (_err) {
    return null;
  }
}
function runStudioEdaLayout(doc, algorithm = "sugiyama") {
  const s = effectiveGridStep(doc.grid, doc.subdivisions);
  const scale = gridPinScale(doc.grid);
  const nodeIds = [
    ...doc.devices.map((d) => d.id),
    ...doc.junctions.map((j) => j.id)
  ];
  if (!nodeIds.length) return;
  const getPos = (id) => {
    const d = doc.devices.find((x) => x.id === id);
    if (d) return { x: d.x, y: d.y };
    const j = doc.junctions.find((x) => x.id === id);
    return j ? { x: j.x, y: j.y } : { x: 0, y: 0 };
  };
  const setPos = (id, x, y) => {
    const d = doc.devices.find((x2) => x2.id === id);
    if (d) {
      const snapped = snapDeviceByBestPin(d, x, y, s, true, doc.grid);
      d.x = snapped.x;
      d.y = snapped.y;
      d.pins = computeDevicePins(d, doc.grid);
      return;
    }
    const j = doc.junctions.find((x2) => x2.id === id);
    if (j) {
      j.x = snap(x, s);
      j.y = snap(y, s);
    }
  };
  const adjOut = /* @__PURE__ */ new Map();
  const adjIn = /* @__PURE__ */ new Map();
  for (const id of nodeIds) {
    adjOut.set(id, []);
    adjIn.set(id, []);
  }
  for (const w of doc.wires) {
    if (adjOut.has(w.fromNodeId) && adjIn.has(w.toNodeId) && w.fromNodeId !== w.toNodeId) {
      adjOut.get(w.fromNodeId).push(w.toNodeId);
      adjIn.get(w.toNodeId).push(w.fromNodeId);
    }
  }
  if (algorithm === "force") {
    const pos = /* @__PURE__ */ new Map();
    const disp = /* @__PURE__ */ new Map();
    nodeIds.forEach((id, i) => {
      const p = getPos(id);
      pos.set(id, { x: p.x || i % 5 * 100 * scale, y: p.y || Math.floor(i / 5) * 80 * scale });
      disp.set(id, { x: 0, y: 0 });
    });
    const k = 110 * scale;
    let temp = 80 * scale;
    for (let iter = 0; iter < 60; iter += 1) {
      for (const id of nodeIds) {
        const d = disp.get(id);
        d.x = 0;
        d.y = 0;
      }
      for (let i = 0; i < nodeIds.length; i += 1) {
        for (let j = i + 1; j < nodeIds.length; j += 1) {
          const u = nodeIds[i];
          const v = nodeIds[j];
          const pu = pos.get(u);
          const pv = pos.get(v);
          let dx = pu.x - pv.x;
          let dy = pu.y - pv.y;
          const dist = Math.max(1, Math.hypot(dx, dy));
          const rep = k * k / dist;
          dx /= dist;
          dy /= dist;
          disp.get(u).x += dx * rep;
          disp.get(u).y += dy * rep;
          disp.get(v).x -= dx * rep;
          disp.get(v).y -= dy * rep;
        }
      }
      for (const w of doc.wires) {
        const pu = pos.get(w.fromNodeId);
        const pv = pos.get(w.toNodeId);
        if (!pu || !pv || w.fromNodeId === w.toNodeId) continue;
        let dx = pu.x - pv.x;
        let dy = pu.y - pv.y;
        const dist = Math.max(1, Math.hypot(dx, dy));
        const att = dist * dist / k;
        dx /= dist;
        dy /= dist;
        disp.get(w.fromNodeId).x -= dx * att;
        disp.get(w.fromNodeId).y -= dy * att;
        disp.get(w.toNodeId).x += dx * att;
        disp.get(w.toNodeId).y += dy * att;
      }
      for (const id of nodeIds) {
        const p = pos.get(id);
        const d = disp.get(id);
        const dl = Math.max(1e-6, Math.hypot(d.x, d.y));
        const stepLen = Math.min(dl, temp);
        p.x += d.x / dl * stepLen;
        p.y += d.y / dl * stepLen;
      }
      temp *= 0.94;
    }
    for (const id of nodeIds) {
      const p = pos.get(id);
      setPos(id, p.x, p.y);
    }
  } else {
    const indeg = /* @__PURE__ */ new Map();
    nodeIds.forEach((id) => indeg.set(id, (adjIn.get(id) || []).length));
    const rank = /* @__PURE__ */ new Map();
    const q = nodeIds.filter((id) => (indeg.get(id) || 0) === 0);
    q.forEach((id) => rank.set(id, 0));
    const seen = /* @__PURE__ */ new Set();
    while (seen.size < nodeIds.length) {
      if (!q.length) {
        const rem = nodeIds.filter((id) => !seen.has(id)).sort((a, b) => (indeg.get(a) || 0) - (indeg.get(b) || 0));
        if (!rem.length) break;
        if (!rank.has(rem[0])) rank.set(rem[0], 0);
        q.push(rem[0]);
      }
      const cur = q.shift();
      if (seen.has(cur)) continue;
      seen.add(cur);
      const r = rank.get(cur) || 0;
      for (const nxt of adjOut.get(cur) || []) {
        if (!seen.has(nxt)) rank.set(nxt, Math.max(rank.get(nxt) || 0, r + 1));
        indeg.set(nxt, Math.max(0, (indeg.get(nxt) || 0) - 1));
        if ((indeg.get(nxt) || 0) === 0 && !seen.has(nxt)) q.push(nxt);
      }
    }
    const groups = /* @__PURE__ */ new Map();
    nodeIds.forEach((id) => {
      const r = rank.get(id) || 0;
      if (!groups.has(r)) groups.set(r, []);
      groups.get(r).push(id);
    });
    const ranks = Array.from(groups.keys()).sort((a, b) => a - b);
    for (let sweep = 0; sweep < 4; sweep += 1) {
      for (let i = 1; i < ranks.length; i += 1) {
        const prev = new Map(groups.get(ranks[i - 1]).map((id, idx) => [id, idx]));
        const cur = groups.get(ranks[i]);
        cur.sort((a, b) => {
          const pa = (adjIn.get(a) || []).map((x) => prev.get(x)).filter((v) => v !== void 0);
          const pb = (adjIn.get(b) || []).map((x) => prev.get(x)).filter((v) => v !== void 0);
          const ba = pa.length ? pa.reduce((t, v) => t + v, 0) / pa.length : cur.indexOf(a);
          const bb = pb.length ? pb.reduce((t, v) => t + v, 0) / pb.length : cur.indexOf(b);
          return ba - bb;
        });
      }
      for (let i = ranks.length - 2; i >= 0; i -= 1) {
        const next = new Map(groups.get(ranks[i + 1]).map((id, idx) => [id, idx]));
        const cur = groups.get(ranks[i]);
        cur.sort((a, b) => {
          const sa = (adjOut.get(a) || []).map((x) => next.get(x)).filter((v) => v !== void 0);
          const sb = (adjOut.get(b) || []).map((x) => next.get(x)).filter((v) => v !== void 0);
          const ba = sa.length ? sa.reduce((t, v) => t + v, 0) / sa.length : cur.indexOf(a);
          const bb = sb.length ? sb.reduce((t, v) => t + v, 0) / sb.length : cur.indexOf(b);
          return ba - bb;
        });
      }
    }
    const rStep = Math.round(120 * scale / s) * s;
    const lStep = Math.round(80 * scale / s) * s;
    const maxLen = Math.max(...ranks.map((r) => groups.get(r).length), 1);
    ranks.forEach((r, ri) => {
      const ids = groups.get(r);
      const yOff = (maxLen - ids.length) / 2;
      ids.forEach((id, li) => {
        setPos(id, ri * rStep, (li + yOff) * lStep);
      });
    });
  }
  for (const w of doc.wires) {
    const devA = doc.devices.find((d) => d.id === w.fromNodeId);
    const jnA = doc.junctions.find((j) => j.id === w.fromNodeId);
    const pinA = devA ? devA.pins.find((p) => p.name === w.fromPin) || devA.pins[0] : null;
    const aPt = pinA ? { x: pinA.x, y: pinA.y } : jnA ? { x: jnA.x, y: jnA.y } : w.points[0];
    const aN = pinA ? { x: pinA.nx, y: pinA.ny } : { x: 0, y: 0 };
    const devB = doc.devices.find((d) => d.id === w.toNodeId);
    const jnB = doc.junctions.find((j) => j.id === w.toNodeId);
    const pinB = devB ? devB.pins.find((p) => p.name === w.toPin) || devB.pins[0] : null;
    const bPt = pinB ? { x: pinB.x, y: pinB.y } : jnB ? { x: jnB.x, y: jnB.y } : w.points[w.points.length - 1];
    const bN = pinB ? { x: pinB.nx, y: pinB.ny } : { x: 0, y: 0 };
    w.points = routeWithStubs(aPt, aN, bPt, bN, s);
    w.manual = false;
  }
}
export {
  DEFAULT_GRID,
  DEFAULT_SUBDIVISIONS,
  FALLBACK_SYMBOLS,
  STUDIO_WORKSPACE_KEY,
  STYLE_ID,
  SVG_NS,
  UNIVERSAL_CATEGORY_LABELS,
  UNIVERSAL_SYMBOLS,
  computeDevicePins,
  effectiveGridStep,
  ensureStudioStyles,
  escapeXml,
  formatDeviceValue,
  gridPinScale,
  importDocFromCurrentScene,
  isOnGrid,
  loadStudioWorkspace,
  lookupSymbolDef,
  projectPointToSegment,
  rawPinsForKind,
  routeWithStubs,
  runStudioEdaLayout,
  saveStudioWorkspace,
  snap,
  snapDeviceByBestPin,
  transformPinLocal,
  uid
};
