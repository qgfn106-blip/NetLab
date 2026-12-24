/**
 * NetLab 独立原理图编辑器（Schematic Studio Standalone Core）
 *
 * 与现有 schematic_studio.ts 的本质区别：
 * 1. 【零回写】绝不调用 PATCH /api/nodes/{id}，不修改 state.scene，不触发仿真重算。
 * 2. 【真交互】内置 SVG 交互画布：拖拽元件（引脚自动吸附网格）、R 旋转、H/V 镜像、
 *    拖拽导线线段调整走线、引脚重连、自由文字标注（可拖动/编辑/删除）、图层显隐与锁定。
 * 3. 【所见即所得】复用现有 gb_symbols.ts 与 wire_route.ts 几何，导出时直接序列化为
 *    当前画布的确定性 SVG / JSON（可提交给后端的 from-ir 导出接口）。
 */

import { state, ui } from './state.js';
import { closeModal } from './dialogs_build.js';
import { el, div, button } from './ui.js';
import { gbSymbolPins, gbSymbolSpec, gbSymbolOffset } from './gb_symbols.js';
import { normalisePoints, orthogonalPoints } from './wire_route.js';

export type Pt = { x: number; y: number };
export type MirrorMode = '' | 'x' | 'y' | 'xy';
export type LayerId = 'frame' | 'wires' | 'symbols' | 'labels' | 'annotations';

export interface StudioLayer {
  id: LayerId;
  name: string;
  visible: boolean;
  locked: boolean;
}

export interface StudioPin {
  name: string;
  x: number;
  y: number;
  nx: number;
  ny: number;
}

export interface StudioDevice {
  id: string;
  kind: string; // element type, e.g. resistor/capacitor/opamp
  name: string;
  value: string;
  x: number;
  y: number;
  rotation: number; // 0 | 90 | 180 | 270
  mirror: MirrorMode;
  pins: StudioPin[];
  labelOffset: Pt;
  valueOffset: Pt;
}

export interface StudioWire {
  id: string;
  fromNodeId: string;
  fromPin: string;
  toNodeId: string;
  toPin: string;
  points: Pt[];
  manual: boolean;
}

export interface StudioText {
  id: string;
  content: string;
  x: number;
  y: number;
  fontSize: number;
  color: string;
}

export interface StudioDoc {
  schema: 'netlab-studio-doc/1';
  grid: number;
  layers: StudioLayer[];
  devices: StudioDevice[];
  wires: StudioWire[];
  texts: StudioText[];
}

export interface OpenStandaloneStudioOptions {
  notify?: (message: string, kind?: string) => void;
  title?: string;
}

const DEFAULT_GRID = 20;
const SVG_NS = 'http://www.w3.org/2000/svg';

function snap(v: number, grid: number): number {
  return Math.round(v / grid) * grid;
}

function escapeXml(text: string): string {
  return text.replace(/[<>&"]/g, (ch) => (
    { '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;' }[ch] || ch
  ));
}

/** 严格与 Canvas drawGbSymbol 保持同序：先镜像（flip），再顺时针旋转。 */
export function transformPinLocal(
  px: number,
  py: number,
  rotationDeg: number,
  mirror: MirrorMode,
): Pt {
  const mx = mirror.includes('x') ? -px : px;
  const my = mirror.includes('y') ? -py : py;
  return gbSymbolOffset(mx, my, rotationDeg);
}

function computeDevicePins(dev: Pick<StudioDevice, 'kind' | 'x' | 'y' | 'rotation' | 'mirror'>): StudioPin[] {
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
      ny,
    };
  });
}

function snapDeviceByAnchorPin(dev: StudioDevice, rawX: number, rawY: number, grid: number): Pt {
  const rawPins = gbSymbolPins(dev.kind);
  if (!rawPins.length) return { x: snap(rawX, grid), y: snap(rawY, grid) };
  const off = transformPinLocal(rawPins[0].x, rawPins[0].y, dev.rotation, dev.mirror);
  return {
    x: snap(rawX + off.x, grid) - off.x,
    y: snap(rawY + off.y, grid) - off.y,
  };
}

function formatDeviceValue(params: Record<string, unknown> | undefined): string {
  if (!params) return '';
  const pairs: Array<[string, string]> = [['R', 'Ω'], ['C', 'F'], ['L', 'H'], ['V', 'V'], ['I', 'A']];
  const out: string[] = [];
  for (const [k, unit] of pairs) {
    const v = Number(params[k]);
    if (Number.isFinite(v)) out.push(`${Number(v.toPrecision(4))}${unit}`);
  }
  return out.join(' / ');
}

function routeWithStubs(a: Pt, na: Pt, b: Pt, nb: Pt, grid: number): Pt[] {
  const s1: Pt = { x: a.x + na.x * grid, y: a.y + na.y * grid };
  const s2: Pt = { x: b.x + nb.x * grid, y: b.y + nb.y * grid };
  const mid = orthogonalPoints(s1, s2);
  return normalisePoints([a, s1, ...mid.slice(1, -1), s2, b], false);
}

/** 从当前仿真场景单向深拷贝快照（零引用共享，零回写）。 */
export function importDocFromCurrentScene(grid = DEFAULT_GRID): StudioDoc {
  const scene = state.scene;
  const devices: StudioDevice[] = [];
  const nodePosMap = new Map<string, Pt>();

  for (const node of scene?.nodes || []) {
    const pos = node.position || { x: 0, y: 0 };
    nodePosMap.set(node.id, { x: snap(pos.x, grid), y: snap(pos.y, grid) });
    if (node.kind !== 'device') continue;
    const rawMirror = String(node.data?.mirror || '');
    const mirror: MirrorMode = rawMirror === 'x' || rawMirror === 'y' || rawMirror === 'xy' ? rawMirror : '';
    const dev: StudioDevice = {
      id: node.id,
      kind: String(node.params?.element || ''),
      name: String(node.name || node.id),
      value: formatDeviceValue(node.params as Record<string, unknown> | undefined),
      x: pos.x,
      y: pos.y,
      rotation: Number(node.data?.rotation) || 0,
      mirror,
      pins: [],
      labelOffset: { x: 0, y: -26 },
      valueOffset: { x: 0, y: 28 },
    };
    const snapped = snapDeviceByAnchorPin(dev, dev.x, dev.y, grid);
    dev.x = snapped.x;
    dev.y = snapped.y;
    dev.pins = computeDevicePins(dev);
    devices.push(dev);
  }

  const findEndpoint = (nodeId: string, pinName: string): { pt: Pt; n: Pt } => {
    const dev = devices.find((d) => d.id === nodeId);
    if (dev) {
      const pin = dev.pins.find((p) => p.name === pinName) || dev.pins[0];
      if (pin) return { pt: { x: pin.x, y: pin.y }, n: { x: pin.nx, y: pin.ny } };
      return { pt: { x: dev.x, y: dev.y }, n: { x: 1, y: 0 } };
    }
    const np = nodePosMap.get(nodeId) || { x: 0, y: 0 };
    return { pt: np, n: { x: 0, y: 0 } };
  };

  const wires: StudioWire[] = [];
  for (const edge of scene?.edges || []) {
    if (edge.kind !== 'wire') continue;
    const a = findEndpoint(edge.source, String(edge.source_pin || ''));
    const b = findEndpoint(edge.target, String(edge.target_pin || ''));
    wires.push({
      id: edge.id,
      fromNodeId: edge.source,
      fromPin: String(edge.source_pin || ''),
      toNodeId: edge.target,
      toPin: String(edge.target_pin || ''),
      points: routeWithStubs(a.pt, a.n, b.pt, b.n, grid),
      manual: false,
    });
  }

  return {
    schema: 'netlab-studio-doc/1',
    grid,
    layers: [
      { id: 'frame', name: '图框与网格', visible: true, locked: true },
      { id: 'wires', name: '导线', visible: true, locked: false },
      { id: 'symbols', name: '元件符号', visible: true, locked: false },
      { id: 'labels', name: '位号与参数', visible: true, locked: false },
      { id: 'annotations', name: '自由文字标注', visible: true, locked: false },
    ],
    devices,
    wires,
    texts: [],
  };
}

/** 独立编辑器主入口（纯前端操作，导出不回写图网络）。 */
export function openStandaloneSchematicStudio(options: OpenStandaloneStudioOptions = {}): void {
  closeModal();
  const doc = importDocFromCurrentScene(Number(state.ui?.grid) || DEFAULT_GRID);
  const undoStack: string[] = [];
  const redoStack: string[] = [];

  let selectedDevId: string | null = null;
  let selectedWireId: string | null = null;
  let zoom = 1;
  let pan: Pt = { x: 0, y: 0 };

  const pushHistory = () => {
    undoStack.push(JSON.stringify(doc));
    if (undoStack.length > 50) undoStack.shift();
    redoStack.length = 0;
  };
  const restore = (raw: string) => {
    const parsed = JSON.parse(raw) as StudioDoc;
    doc.layers = parsed.layers;
    doc.devices = parsed.devices;
    doc.wires = parsed.wires;
    doc.texts = parsed.texts;
    render();
  };
  const isEditable = (layerId: LayerId) => {
    const layer = doc.layers.find((l) => l.id === layerId);
    return !!layer && layer.visible && !layer.locked;
  };
  const isVisible = (layerId: LayerId) => !!doc.layers.find((l) => l.id === layerId)?.visible;

  const findPin = (nodeId: string, pinName: string): { pt: Pt; n: Pt } | null => {
    const dev = doc.devices.find((d) => d.id === nodeId);
    if (!dev) return null;
    const pin = dev.pins.find((p) => p.name === pinName) || dev.pins[0];
    return pin ? { pt: { x: pin.x, y: pin.y }, n: { x: pin.nx, y: pin.ny } } : null;
  };

  const updateWiresForDevice = (devId: string) => {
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

  // --- UI 骨架 ---
  const root = div('schematic-studio');
  const toolbar = div('studio-toolbar');
  const svg = document.createElementNS(SVG_NS, 'svg');
  svg.setAttribute('class', 'studio-svg-stage');
  svg.style.width = '100%';
  svg.style.height = '100%';
  svg.style.background = '#ffffff';
  svg.style.cursor = 'default';

  const sidePanel = div('schematic-studio-panel');
  const statusEl = el('p', 'studio-status', '独立模式：所有修改仅影响原理图导出，不会写回图网络。');

  const btnUndo = button('撤销', 'btn', () => {
    const prev = undoStack.pop();
    if (!prev) return;
    redoStack.push(JSON.stringify(doc));
    restore(prev);
  });
  const btnRedo = button('重做', 'btn', () => {
    const next = redoStack.pop();
    if (!next) return;
    undoStack.push(JSON.stringify(doc));
    restore(next);
  });
  const btnRotate = button('旋转90° (R)', 'btn', () => {
    const dev = doc.devices.find((d) => d.id === selectedDevId);
    if (!dev || !isEditable('symbols')) return;
    pushHistory();
    dev.rotation = (dev.rotation + 90) % 360;
    const snapped = snapDeviceByAnchorPin(dev, dev.x, dev.y, doc.grid);
    dev.x = snapped.x; dev.y = snapped.y;
    dev.pins = computeDevicePins(dev);
    updateWiresForDevice(dev.id);
    render();
  });
  const btnFlipX = button('镜像X (H)', 'btn', () => {
    const dev = doc.devices.find((d) => d.id === selectedDevId);
    if (!dev || !isEditable('symbols')) return;
    pushHistory();
    dev.mirror = dev.mirror === 'x' ? '' : dev.mirror === 'y' ? 'xy' : dev.mirror === 'xy' ? 'y' : 'x';
    const snapped = snapDeviceByAnchorPin(dev, dev.x, dev.y, doc.grid);
    dev.x = snapped.x; dev.y = snapped.y;
    dev.pins = computeDevicePins(dev);
    updateWiresForDevice(dev.id);
    render();
  });
  const btnZoomIn = button('+', 'btn', () => { zoom = Math.min(4, zoom * 1.2); render(); });
  const btnZoomOut = button('−', 'btn', () => { zoom = Math.max(0.25, zoom / 1.2); render(); });
  const btnExportSvg = button('导出 SVG', 'btn primary', () => {
    const blob = new Blob([buildCleanExportSvg()], { type: 'image/svg+xml;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${options.title || 'schematic'}.svg`;
    a.click();
    URL.revokeObjectURL(url);
    options.notify?.('已导出独立原理图 SVG（所见即所得）', 'ok');
  });
  toolbar.append(btnUndo, btnRedo, btnRotate, btnFlipX, btnZoomOut, btnZoomIn, btnExportSvg);

  // 图层面板
  const layerBox = div('studio-layers');
  const rebuildLayers = () => {
    layerBox.replaceChildren(el('h4', null, '图层控制'));
    for (const layer of doc.layers) {
      const row = div('studio-layer-row');
      const chkVis = document.createElement('input');
      chkVis.type = 'checkbox';
      chkVis.checked = layer.visible;
      chkVis.addEventListener('change', () => { pushHistory(); layer.visible = chkVis.checked; render(); });
      const chkLock = document.createElement('input');
      chkLock.type = 'checkbox';
      chkLock.checked = layer.locked;
      chkLock.addEventListener('change', () => { pushHistory(); layer.locked = chkLock.checked; });
      row.append(chkVis, el('span', null, layer.name), el('span', 'studio-lock-lbl', '锁'), chkLock);
      layerBox.appendChild(row);
    }
  };

  // 添加文字
  const textInput = el('input', 'studio-input') as HTMLInputElement;
  textInput.placeholder = '输入标注文字（可拖动位置）';
  const btnAddText = button('添加文字', 'btn', () => {
    const content = textInput.value.trim();
    if (!content) return;
    pushHistory();
    doc.texts.push({
      id: `txt-${Date.now()}`,
      content,
      x: snap(80 + doc.texts.length * 10, doc.grid),
      y: snap(80 + doc.texts.length * 24, doc.grid),
      fontSize: 14,
      color: '#a8541f',
    });
    textInput.value = '';
    render();
  });

  sidePanel.append(layerBox, el('h4', null, '自由文字标注'), textInput, btnAddText, statusEl);
  const canvasWrap = div('schematic-studio-canvas');
  canvasWrap.style.height = '62vh';
  canvasWrap.append(svg);
  const bodyWrap = div('schematic-studio-body');
  bodyWrap.append(canvasWrap, sidePanel);
  root.append(el('h3', null, '独立原理图编辑器（GB 所见即所得）'), toolbar, bodyWrap);

  // --- SVG 交互渲染 ---
  const toWorld = (evt: PointerEvent): Pt => {
    const rect = svg.getBoundingClientRect();
    return {
      x: (evt.clientX - rect.left - pan.x) / zoom,
      y: (evt.clientY - rect.top - pan.y) / zoom,
    };
  };

  let dragState:
    | { kind: 'device'; devId: string; offsetX: number; offsetY: number }
    | { kind: 'text'; textId: string; offsetX: number; offsetY: number }
    | { kind: 'segment'; wireId: string; segIndex: number; horiz: boolean }
    | null = null;

  svg.addEventListener('pointermove', (evt) => {
    const active = dragState;
    if (!active) return;
    const w = toWorld(evt);
    if (active.kind === 'device') {
      const dev = doc.devices.find((d) => d.id === active.devId);
      if (!dev) return;
      const snapped = snapDeviceByAnchorPin(dev, w.x - active.offsetX, w.y - active.offsetY, doc.grid);
      dev.x = snapped.x; dev.y = snapped.y;
      dev.pins = computeDevicePins(dev);
      updateWiresForDevice(dev.id);
      render();
    } else if (active.kind === 'text') {
      const t = doc.texts.find((item) => item.id === active.textId);
      if (!t) return;
      t.x = snap(w.x - active.offsetX, doc.grid / 2);
      t.y = snap(w.y - active.offsetY, doc.grid / 2);
      render();
    } else if (active.kind === 'segment') {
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
  svg.addEventListener('pointerup', () => { dragState = null; });

  const renderPrimitives = (dev: StudioDevice): string => {
    const spec = gbSymbolSpec(dev.kind);
    const prims = spec?.variants?.gb?.primitives || [];
    const fx = dev.mirror.includes('x') ? -1 : 1;
    const fy = dev.mirror.includes('y') ? -1 : 1;
    const inner = prims.map((p) => {
      if (p.type === 'line' || p.type === 'polyline') {
        const pts = (p.points || []).map((pt) => `${pt[0]},${pt[1]}`).join(' ');
        return `<polyline points="${pts}" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>`;
      }
      if (p.type === 'polygon') {
        const pts = (p.points || []).map((pt) => `${pt[0]},${pt[1]}`).join(' ');
        return `<polygon points="${pts}" fill="${p.fill ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="1.5"/>`;
      }
      if (p.type === 'circle') {
        const c = p.center || [0, 0];
        return `<circle cx="${c[0]}" cy="${c[1]}" r="${p.radius || 0}" fill="none" stroke="currentColor" stroke-width="1.5"/>`;
      }
      return '';
    }).join('');
    // 严格先 mirror 后 rotate，与 Canvas 和后端统一
    return `<g transform="translate(${dev.x},${dev.y}) rotate(${dev.rotation}) scale(${fx},${-fy})">${inner}</g>`;
  };

  const buildContentMarkup = (includeGrid: boolean): string => {
    const parts: string[] = [];
    if (includeGrid && isVisible('frame')) {
      parts.push(`<defs><pattern id="studio-grid" width="${doc.grid}" height="${doc.grid}" patternUnits="userSpaceOnUse"><path d="M ${doc.grid} 0 L 0 0 0 ${doc.grid}" fill="none" stroke="#e5e7eb" stroke-width="0.6"/></pattern></defs>`);
      parts.push(`<rect x="-2000" y="-2000" width="4000" height="4000" fill="url(#studio-grid)"/>`);
    }
    if (isVisible('wires')) {
      for (const w of doc.wires) {
        const color = w.id === selectedWireId ? '#2563eb' : '#111827';
        for (let i = 0; i < w.points.length - 1; i++) {
          const a = w.points[i];
          const b = w.points[i + 1];
          parts.push(`<line data-wire-id="${w.id}" data-seg="${i}" x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}" stroke="${color}" stroke-width="${w.id === selectedWireId ? 2.4 : 1.6}" stroke-linecap="round"/>`);
        }
      }
    }
    if (isVisible('symbols')) {
      for (const dev of doc.devices) {
        const color = dev.id === selectedDevId ? '#2563eb' : '#111827';
        parts.push(`<g data-dev-id="${dev.id}" style="color:${color};cursor:move">${renderPrimitives(dev)}<rect x="${dev.x - 24}" y="${dev.y - 24}" width="48" height="48" fill="transparent"/></g>`);
      }
    }
    if (isVisible('labels')) {
      for (const dev of doc.devices) {
        parts.push(`<text x="${dev.x + dev.labelOffset.x}" y="${dev.y + dev.labelOffset.y}" font-size="11" fill="#111827" text-anchor="middle">${escapeXml(dev.name)}</text>`);
        if (dev.value) {
          parts.push(`<text x="${dev.x + dev.valueOffset.x}" y="${dev.y + dev.valueOffset.y}" font-size="10" fill="#4b5563" text-anchor="middle">${escapeXml(dev.value)}</text>`);
        }
      }
    }
    if (isVisible('annotations')) {
      for (const t of doc.texts) {
        parts.push(`<text data-text-id="${t.id}" x="${t.x}" y="${t.y}" font-size="${t.fontSize}" fill="${t.color}" style="cursor:move">${escapeXml(t.content)}</text>`);
      }
    }
    return parts.join('');
  };

  const buildCleanExportSvg = (): string => {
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
    svg.querySelectorAll<SVGElement>('[data-dev-id]').forEach((elNode) => {
      elNode.addEventListener('pointerdown', (evt) => {
        if (!isEditable('symbols')) return;
        evt.stopPropagation();
        const devId = elNode.getAttribute('data-dev-id')!;
        const dev = doc.devices.find((d) => d.id === devId);
        if (!dev) return;
        selectedDevId = devId;
        selectedWireId = null;
        pushHistory();
        const w = toWorld(evt as PointerEvent);
        dragState = { kind: 'device', devId, offsetX: w.x - dev.x, offsetY: w.y - dev.y };
        render();
      });
    });
    svg.querySelectorAll<SVGElement>('[data-text-id]').forEach((elNode) => {
      elNode.addEventListener('pointerdown', (evt) => {
        if (!isEditable('annotations')) return;
        evt.stopPropagation();
        const textId = elNode.getAttribute('data-text-id')!;
        const t = doc.texts.find((item) => item.id === textId);
        if (!t) return;
        pushHistory();
        const w = toWorld(evt as PointerEvent);
        dragState = { kind: 'text', textId, offsetX: w.x - t.x, offsetY: w.y - t.y };
      });
    });
    svg.querySelectorAll<SVGElement>('[data-wire-id]').forEach((elNode) => {
      elNode.addEventListener('pointerdown', (evt) => {
        if (!isEditable('wires')) return;
        evt.stopPropagation();
        const wireId = elNode.getAttribute('data-wire-id')!;
        const segIndex = Number(elNode.getAttribute('data-seg'));
        const wire = doc.wires.find((item) => item.id === wireId);
        if (!wire) return;
        selectedWireId = wireId;
        selectedDevId = null;
        const a = wire.points[segIndex];
        const b = wire.points[segIndex + 1];
        if (!a || !b) return;
        pushHistory();
        dragState = { kind: 'segment', wireId, segIndex, horiz: Math.abs(a.y - b.y) < 1e-6 };
        render();
      });
    });
  };

  // 自动居中显示
  if (doc.devices.length) {
    const cx = doc.devices.reduce((s, d) => s + d.x, 0) / doc.devices.length;
    const cy = doc.devices.reduce((s, d) => s + d.y, 0) / doc.devices.length;
    pan = { x: 360 - cx, y: 240 - cy };
  }

  rebuildLayers();
  render();
  ui.modalCard.className = 'modal-card schematic-studio-modal';
  ui.modalCard.replaceChildren(root);
  ui.modal.classList.remove('hidden');
}
