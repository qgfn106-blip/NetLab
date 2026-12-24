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
  const fb = FALLBACK_SYMBOLS[kind];
  if (fb) return fb.pins.map((p) => ({ ...p }));
  return [{ name: "1", x: -20, y: 0 }, { name: "2", x: 20, y: 0 }];
}
function transformPinLocal(px, py, rotationDeg, mirror) {
  const mx = mirror.includes("x") ? -px : px;
  const my = mirror.includes("y") ? -py : py;
  return gbSymbolOffset(mx, my, rotationDeg);
}
function computeDevicePins(dev) {
  return rawPinsForKind(dev.kind).map((p) => {
    const off = transformPinLocal(p.x, p.y, dev.rotation, dev.mirror);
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
function snapDeviceByBestPin(dev, rawX, rawY, step, snapEnabled) {
  if (!snapEnabled) return { x: rawX, y: rawY };
  const rawPins = rawPinsForKind(dev.kind);
  if (!rawPins.length) return { x: snap(rawX, step), y: snap(rawY, step) };
  const offsets = rawPins.map((p) => transformPinLocal(p.x, p.y, dev.rotation, dev.mirror));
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
  const devices = [];
  const junctions = [];
  const nodePosMap = /* @__PURE__ */ new Map();
  for (const node of scene?.nodes || []) {
    const pos = node.position || { x: 0, y: 0 };
    const snappedNode = { x: snap(pos.x, step), y: snap(pos.y, step) };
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
      x: pos.x,
      y: pos.y,
      rotation: Number(node.data?.rotation) || 0,
      mirror,
      pins: [],
      labelOffset: { x: 0, y: -26 },
      valueOffset: { x: 0, y: 28 }
    };
    const snapped = snapDeviceByBestPin(dev, dev.x, dev.y, step, true);
    dev.x = snapped.x;
    dev.y = snapped.y;
    dev.pins = computeDevicePins(dev);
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
export {
  DEFAULT_GRID,
  DEFAULT_SUBDIVISIONS,
  FALLBACK_SYMBOLS,
  STYLE_ID,
  SVG_NS,
  computeDevicePins,
  effectiveGridStep,
  ensureStudioStyles,
  escapeXml,
  formatDeviceValue,
  importDocFromCurrentScene,
  isOnGrid,
  rawPinsForKind,
  routeWithStubs,
  snap,
  snapDeviceByBestPin,
  transformPinLocal,
  uid
};
