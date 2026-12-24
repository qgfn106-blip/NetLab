import { state, ui } from "./state.js";
import { closeModal } from "./dialogs_build.js";
import { el, div, button } from "./ui.js";
import { gbSymbolPins, gbSymbolSpec, gbSymbolOffset } from "./gb_symbols.js";
import { normalisePoints, orthogonalPoints } from "./wire_route.js";
const DEFAULT_GRID = 20;
const SVG_NS = "http://www.w3.org/2000/svg";
function snap(v, grid) {
  return Math.round(v / grid) * grid;
}
function escapeXml(text) {
  return text.replace(/[<>&"]/g, (ch) => ({ "<": "&lt;", ">": "&gt;", "&": "&amp;", '"': "&quot;" })[ch] || ch);
}
function transformPinLocal(px, py, rotationDeg, mirror) {
  const mx = mirror.includes("x") ? -px : px;
  const my = mirror.includes("y") ? -py : py;
  return gbSymbolOffset(mx, my, rotationDeg);
}
function computeDevicePins(dev) {
  const rawPins = gbSymbolPins(dev.kind);
  return rawPins.map((p) => {
    const off = transformPinLocal(p.x, p.y, dev.rotation, dev.mirror);
    const len = Math.hypot(p.x, p.y) || 1;
    const norm = transformPinLocal(p.x / len, p.y / len, dev.rotation, dev.mirror);
    const nx = Math.abs(norm.x) >= Math.abs(norm.y) ? Math.sign(norm.x) : 0;
    const ny = Math.abs(norm.x) >= Math.abs(norm.y) ? 0 : Math.sign(norm.y);
    return {
      name: p.name,
      x: dev.x + off.x,
      y: dev.y + off.y,
      nx,
      ny
    };
  });
}
function snapDeviceByAnchorPin(dev, rawX, rawY, grid) {
  const rawPins = gbSymbolPins(dev.kind);
  if (!rawPins.length) return { x: snap(rawX, grid), y: snap(rawY, grid) };
  const off = transformPinLocal(rawPins[0].x, rawPins[0].y, dev.rotation, dev.mirror);
  return {
    x: snap(rawX + off.x, grid) - off.x,
    y: snap(rawY + off.y, grid) - off.y
  };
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
function routeWithStubs(a, na, b, nb, grid) {
  const s1 = { x: a.x + na.x * grid, y: a.y + na.y * grid };
  const s2 = { x: b.x + nb.x * grid, y: b.y + nb.y * grid };
  const mid = orthogonalPoints(s1, s2);
  return normalisePoints([a, s1, ...mid.slice(1, -1), s2, b], false);
}
function importDocFromCurrentScene(grid = DEFAULT_GRID) {
  const scene = state.scene;
  const devices = [];
  const nodePosMap = /* @__PURE__ */ new Map();
  for (const node of scene?.nodes || []) {
    const pos = node.position || { x: 0, y: 0 };
    nodePosMap.set(node.id, { x: snap(pos.x, grid), y: snap(pos.y, grid) });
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
    const snapped = snapDeviceByAnchorPin(dev, dev.x, dev.y, grid);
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
      points: routeWithStubs(a.pt, a.n, b.pt, b.n, grid),
      manual: false
    });
  }
  return {
    schema: "netlab-studio-doc/1",
    grid,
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
function openStandaloneSchematicStudio(options = {}) {
  closeModal();
  const doc = importDocFromCurrentScene(Number(state.ui?.grid) || DEFAULT_GRID);
  const undoStack = [];
  const redoStack = [];
  let selectedDevId = null;
  let selectedWireId = null;
  let zoom = 1;
  let pan = { x: 0, y: 0 };
  const pushHistory = () => {
    undoStack.push(JSON.stringify(doc));
    if (undoStack.length > 50) undoStack.shift();
    redoStack.length = 0;
  };
  const restore = (raw) => {
    const parsed = JSON.parse(raw);
    doc.layers = parsed.layers;
    doc.devices = parsed.devices;
    doc.wires = parsed.wires;
    doc.texts = parsed.texts;
    render();
  };
  const isEditable = (layerId) => {
    const layer = doc.layers.find((l) => l.id === layerId);
    return !!layer && layer.visible && !layer.locked;
  };
  const isVisible = (layerId) => !!doc.layers.find((l) => l.id === layerId)?.visible;
  const findPin = (nodeId, pinName) => {
    const dev = doc.devices.find((d) => d.id === nodeId);
    if (!dev) return null;
    const pin = dev.pins.find((p) => p.name === pinName) || dev.pins[0];
    return pin ? { pt: { x: pin.x, y: pin.y }, n: { x: pin.nx, y: pin.ny } } : null;
  };
  const updateWiresForDevice = (devId) => {
    for (const w of doc.wires) {
      if (w.fromNodeId !== devId && w.toNodeId !== devId) continue;
      const a = findPin(w.fromNodeId, w.fromPin) || { pt: w.points[0], n: { x: 0, y: 0 } };
      const b = findPin(w.toNodeId, w.toPin) || { pt: w.points[w.points.length - 1], n: { x: 0, y: 0 } };
      if (!w.manual) {
        w.points = routeWithStubs(a.pt, a.n, b.pt, b.n, doc.grid);
      } else if (w.points.length >= 2) {
        const pts = w.points.map((p) => ({ ...p }));
        pts[0] = { ...a.pt };
        pts[pts.length - 1] = { ...b.pt };
        w.points = normalisePoints(pts, false);
      }
    }
  };
  const root = div("schematic-studio");
  const toolbar = div("studio-toolbar");
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("class", "studio-svg-stage");
  svg.style.width = "100%";
  svg.style.height = "100%";
  svg.style.background = "#ffffff";
  svg.style.cursor = "default";
  const sidePanel = div("schematic-studio-panel");
  const statusEl = el("p", "studio-status", "\u72EC\u7ACB\u6A21\u5F0F\uFF1A\u6240\u6709\u4FEE\u6539\u4EC5\u5F71\u54CD\u539F\u7406\u56FE\u5BFC\u51FA\uFF0C\u4E0D\u4F1A\u5199\u56DE\u56FE\u7F51\u7EDC\u3002");
  const btnUndo = button("\u64A4\u9500", "btn", () => {
    const prev = undoStack.pop();
    if (!prev) return;
    redoStack.push(JSON.stringify(doc));
    restore(prev);
  });
  const btnRedo = button("\u91CD\u505A", "btn", () => {
    const next = redoStack.pop();
    if (!next) return;
    undoStack.push(JSON.stringify(doc));
    restore(next);
  });
  const btnRotate = button("\u65CB\u8F6C90\xB0 (R)", "btn", () => {
    const dev = doc.devices.find((d) => d.id === selectedDevId);
    if (!dev || !isEditable("symbols")) return;
    pushHistory();
    dev.rotation = (dev.rotation + 90) % 360;
    const snapped = snapDeviceByAnchorPin(dev, dev.x, dev.y, doc.grid);
    dev.x = snapped.x;
    dev.y = snapped.y;
    dev.pins = computeDevicePins(dev);
    updateWiresForDevice(dev.id);
    render();
  });
  const btnFlipX = button("\u955C\u50CFX (H)", "btn", () => {
    const dev = doc.devices.find((d) => d.id === selectedDevId);
    if (!dev || !isEditable("symbols")) return;
    pushHistory();
    dev.mirror = dev.mirror === "x" ? "" : dev.mirror === "y" ? "xy" : dev.mirror === "xy" ? "y" : "x";
    const snapped = snapDeviceByAnchorPin(dev, dev.x, dev.y, doc.grid);
    dev.x = snapped.x;
    dev.y = snapped.y;
    dev.pins = computeDevicePins(dev);
    updateWiresForDevice(dev.id);
    render();
  });
  const btnZoomIn = button("+", "btn", () => {
    zoom = Math.min(4, zoom * 1.2);
    render();
  });
  const btnZoomOut = button("\u2212", "btn", () => {
    zoom = Math.max(0.25, zoom / 1.2);
    render();
  });
  const btnExportSvg = button("\u5BFC\u51FA SVG", "btn primary", () => {
    const blob = new Blob([buildCleanExportSvg()], { type: "image/svg+xml;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${options.title || "schematic"}.svg`;
    a.click();
    URL.revokeObjectURL(url);
    options.notify?.("\u5DF2\u5BFC\u51FA\u72EC\u7ACB\u539F\u7406\u56FE SVG\uFF08\u6240\u89C1\u5373\u6240\u5F97\uFF09", "ok");
  });
  toolbar.append(btnUndo, btnRedo, btnRotate, btnFlipX, btnZoomOut, btnZoomIn, btnExportSvg);
  const layerBox = div("studio-layers");
  const rebuildLayers = () => {
    layerBox.replaceChildren(el("h4", null, "\u56FE\u5C42\u63A7\u5236"));
    for (const layer of doc.layers) {
      const row = div("studio-layer-row");
      const chkVis = document.createElement("input");
      chkVis.type = "checkbox";
      chkVis.checked = layer.visible;
      chkVis.addEventListener("change", () => {
        pushHistory();
        layer.visible = chkVis.checked;
        render();
      });
      const chkLock = document.createElement("input");
      chkLock.type = "checkbox";
      chkLock.checked = layer.locked;
      chkLock.addEventListener("change", () => {
        pushHistory();
        layer.locked = chkLock.checked;
      });
      row.append(chkVis, el("span", null, layer.name), el("span", "studio-lock-lbl", "\u9501"), chkLock);
      layerBox.appendChild(row);
    }
  };
  const textInput = el("input", "studio-input");
  textInput.placeholder = "\u8F93\u5165\u6807\u6CE8\u6587\u5B57\uFF08\u53EF\u62D6\u52A8\u4F4D\u7F6E\uFF09";
  const btnAddText = button("\u6DFB\u52A0\u6587\u5B57", "btn", () => {
    const content = textInput.value.trim();
    if (!content) return;
    pushHistory();
    doc.texts.push({
      id: `txt-${Date.now()}`,
      content,
      x: snap(80 + doc.texts.length * 10, doc.grid),
      y: snap(80 + doc.texts.length * 24, doc.grid),
      fontSize: 14,
      color: "#a8541f"
    });
    textInput.value = "";
    render();
  });
  sidePanel.append(layerBox, el("h4", null, "\u81EA\u7531\u6587\u5B57\u6807\u6CE8"), textInput, btnAddText, statusEl);
  const canvasWrap = div("schematic-studio-canvas");
  canvasWrap.style.height = "62vh";
  canvasWrap.append(svg);
  const bodyWrap = div("schematic-studio-body");
  bodyWrap.append(canvasWrap, sidePanel);
  root.append(el("h3", null, "\u72EC\u7ACB\u539F\u7406\u56FE\u7F16\u8F91\u5668\uFF08GB \u6240\u89C1\u5373\u6240\u5F97\uFF09"), toolbar, bodyWrap);
  const toWorld = (evt) => {
    const rect = svg.getBoundingClientRect();
    return {
      x: (evt.clientX - rect.left - pan.x) / zoom,
      y: (evt.clientY - rect.top - pan.y) / zoom
    };
  };
  let dragState = null;
  svg.addEventListener("pointermove", (evt) => {
    const active = dragState;
    if (!active) return;
    const w = toWorld(evt);
    if (active.kind === "device") {
      const dev = doc.devices.find((d) => d.id === active.devId);
      if (!dev) return;
      const snapped = snapDeviceByAnchorPin(dev, w.x - active.offsetX, w.y - active.offsetY, doc.grid);
      dev.x = snapped.x;
      dev.y = snapped.y;
      dev.pins = computeDevicePins(dev);
      updateWiresForDevice(dev.id);
      render();
    } else if (active.kind === "text") {
      const t = doc.texts.find((item) => item.id === active.textId);
      if (!t) return;
      t.x = snap(w.x - active.offsetX, doc.grid / 2);
      t.y = snap(w.y - active.offsetY, doc.grid / 2);
      render();
    } else if (active.kind === "segment") {
      const wire = doc.wires.find((item) => item.id === active.wireId);
      if (!wire) return;
      const idx = active.segIndex;
      const a = wire.points[idx];
      const b = wire.points[idx + 1];
      if (!a || !b) return;
      if (active.horiz) {
        const ny = snap(w.y, doc.grid);
        wire.points[idx] = { x: a.x, y: ny };
        wire.points[idx + 1] = { x: b.x, y: ny };
      } else {
        const nx = snap(w.x, doc.grid);
        wire.points[idx] = { x: nx, y: a.y };
        wire.points[idx + 1] = { x: nx, y: b.y };
      }
      wire.manual = true;
      render();
    }
  });
  svg.addEventListener("pointerup", () => {
    dragState = null;
  });
  const renderPrimitives = (dev) => {
    const spec = gbSymbolSpec(dev.kind);
    const prims = spec?.variants?.gb?.primitives || [];
    const fx = dev.mirror.includes("x") ? -1 : 1;
    const fy = dev.mirror.includes("y") ? -1 : 1;
    const inner = prims.map((p) => {
      if (p.type === "line" || p.type === "polyline") {
        const pts = (p.points || []).map((pt) => `${pt[0]},${pt[1]}`).join(" ");
        return `<polyline points="${pts}" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>`;
      }
      if (p.type === "polygon") {
        const pts = (p.points || []).map((pt) => `${pt[0]},${pt[1]}`).join(" ");
        return `<polygon points="${pts}" fill="${p.fill ? "currentColor" : "none"}" stroke="currentColor" stroke-width="1.5"/>`;
      }
      if (p.type === "circle") {
        const c = p.center || [0, 0];
        return `<circle cx="${c[0]}" cy="${c[1]}" r="${p.radius || 0}" fill="none" stroke="currentColor" stroke-width="1.5"/>`;
      }
      return "";
    }).join("");
    return `<g transform="translate(${dev.x},${dev.y}) rotate(${dev.rotation}) scale(${fx},${-fy})">${inner}</g>`;
  };
  const buildContentMarkup = (includeGrid) => {
    const parts = [];
    if (includeGrid && isVisible("frame")) {
      parts.push(`<defs><pattern id="studio-grid" width="${doc.grid}" height="${doc.grid}" patternUnits="userSpaceOnUse"><path d="M ${doc.grid} 0 L 0 0 0 ${doc.grid}" fill="none" stroke="#e5e7eb" stroke-width="0.6"/></pattern></defs>`);
      parts.push(`<rect x="-2000" y="-2000" width="4000" height="4000" fill="url(#studio-grid)"/>`);
    }
    if (isVisible("wires")) {
      for (const w of doc.wires) {
        const color = w.id === selectedWireId ? "#2563eb" : "#111827";
        for (let i = 0; i < w.points.length - 1; i++) {
          const a = w.points[i];
          const b = w.points[i + 1];
          parts.push(`<line data-wire-id="${w.id}" data-seg="${i}" x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}" stroke="${color}" stroke-width="${w.id === selectedWireId ? 2.4 : 1.6}" stroke-linecap="round"/>`);
        }
      }
    }
    if (isVisible("symbols")) {
      for (const dev of doc.devices) {
        const color = dev.id === selectedDevId ? "#2563eb" : "#111827";
        parts.push(`<g data-dev-id="${dev.id}" style="color:${color};cursor:move">${renderPrimitives(dev)}<rect x="${dev.x - 24}" y="${dev.y - 24}" width="48" height="48" fill="transparent"/></g>`);
      }
    }
    if (isVisible("labels")) {
      for (const dev of doc.devices) {
        parts.push(`<text x="${dev.x + dev.labelOffset.x}" y="${dev.y + dev.labelOffset.y}" font-size="11" fill="#111827" text-anchor="middle">${escapeXml(dev.name)}</text>`);
        if (dev.value) {
          parts.push(`<text x="${dev.x + dev.valueOffset.x}" y="${dev.y + dev.valueOffset.y}" font-size="10" fill="#4b5563" text-anchor="middle">${escapeXml(dev.value)}</text>`);
        }
      }
    }
    if (isVisible("annotations")) {
      for (const t of doc.texts) {
        parts.push(`<text data-text-id="${t.id}" x="${t.x}" y="${t.y}" font-size="${t.fontSize}" fill="${t.color}" style="cursor:move">${escapeXml(t.content)}</text>`);
      }
    }
    return parts.join("");
  };
  const buildCleanExportSvg = () => {
    const xs = doc.devices.flatMap((d) => d.pins.map((p) => p.x)).concat(doc.texts.map((t) => t.x));
    const ys = doc.devices.flatMap((d) => d.pins.map((p) => p.y)).concat(doc.texts.map((t) => t.y));
    const minX = (xs.length ? Math.min(...xs) : 0) - 60;
    const minY = (ys.length ? Math.min(...ys) : 0) - 60;
    const maxX = (xs.length ? Math.max(...xs) : 400) + 60;
    const maxY = (ys.length ? Math.max(...ys) : 300) + 60;
    return `<svg xmlns="${SVG_NS}" viewBox="${minX} ${minY} ${maxX - minX} ${maxY - minY}" width="${maxX - minX}" height="${maxY - minY}">${buildContentMarkup(false)}</svg>`;
  };
  const render = () => {
    svg.innerHTML = `<g transform="translate(${pan.x},${pan.y}) scale(${zoom})">${buildContentMarkup(true)}</g>`;
    svg.querySelectorAll("[data-dev-id]").forEach((elNode) => {
      elNode.addEventListener("pointerdown", (evt) => {
        if (!isEditable("symbols")) return;
        evt.stopPropagation();
        const devId = elNode.getAttribute("data-dev-id");
        const dev = doc.devices.find((d) => d.id === devId);
        if (!dev) return;
        selectedDevId = devId;
        selectedWireId = null;
        pushHistory();
        const w = toWorld(evt);
        dragState = { kind: "device", devId, offsetX: w.x - dev.x, offsetY: w.y - dev.y };
        render();
      });
    });
    svg.querySelectorAll("[data-text-id]").forEach((elNode) => {
      elNode.addEventListener("pointerdown", (evt) => {
        if (!isEditable("annotations")) return;
        evt.stopPropagation();
        const textId = elNode.getAttribute("data-text-id");
        const t = doc.texts.find((item) => item.id === textId);
        if (!t) return;
        pushHistory();
        const w = toWorld(evt);
        dragState = { kind: "text", textId, offsetX: w.x - t.x, offsetY: w.y - t.y };
      });
    });
    svg.querySelectorAll("[data-wire-id]").forEach((elNode) => {
      elNode.addEventListener("pointerdown", (evt) => {
        if (!isEditable("wires")) return;
        evt.stopPropagation();
        const wireId = elNode.getAttribute("data-wire-id");
        const segIndex = Number(elNode.getAttribute("data-seg"));
        const wire = doc.wires.find((item) => item.id === wireId);
        if (!wire) return;
        selectedWireId = wireId;
        selectedDevId = null;
        const a = wire.points[segIndex];
        const b = wire.points[segIndex + 1];
        if (!a || !b) return;
        pushHistory();
        dragState = { kind: "segment", wireId, segIndex, horiz: Math.abs(a.y - b.y) < 1e-6 };
        render();
      });
    });
  };
  if (doc.devices.length) {
    const cx = doc.devices.reduce((s, d) => s + d.x, 0) / doc.devices.length;
    const cy = doc.devices.reduce((s, d) => s + d.y, 0) / doc.devices.length;
    pan = { x: 360 - cx, y: 240 - cy };
  }
  rebuildLayers();
  render();
  ui.modalCard.className = "modal-card schematic-studio-modal";
  ui.modalCard.replaceChildren(root);
  ui.modal.classList.remove("hidden");
}
export {
  importDocFromCurrentScene,
  openStandaloneSchematicStudio,
  transformPinLocal
};
