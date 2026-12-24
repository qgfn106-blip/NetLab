import { state, ui } from './state.js';
import { createStudioRenderKit } from './schematic_studio_render.js';
import { installStudioContextMenu } from './schematic_studio_context_menu.js';
import { closeModal } from './dialogs_build.js';
import { el, div, button } from './ui.js';
import { gbSymbolPins, gbSymbolSpec, gbSymbolOffset } from './gb_symbols.js';
import { normalisePoints, orthogonalPoints } from './wire_route.js';
import { DEFAULT_GRID, DEFAULT_SUBDIVISIONS, SVG_NS, STYLE_ID, FALLBACK_SYMBOLS, UNIVERSAL_SYMBOLS, UNIVERSAL_CATEGORY_LABELS, lookupSymbolDef, gridPinScale, projectPointToSegment, saveStudioWorkspace, loadStudioWorkspace, runStudioEdaLayout, effectiveGridStep, snap, uid, escapeXml, isOnGrid, rawPinsForKind, transformPinLocal, computeDevicePins, snapDeviceByBestPin, formatDeviceValue, routeWithStubs, importDocFromCurrentScene, ensureStudioStyles, } from './schematic_studio_core.js';
import type {
  Pt, MirrorMode, LayerId, StudioTool, StudioLayer, StudioPin, StudioDevice, StudioJunction, StudioWire, StudioText, StudioDoc, OpenStandaloneStudioOptions, FallbackSymbolDef,
} from './schematic_studio_core.js';
/** 独立编辑器主入口（纯前端操作，导出不回写图网络）。 */
export function openStandaloneSchematicStudio(options: OpenStandaloneStudioOptions = {}): void {
  closeModal();
  ensureStudioStyles();
  const initialGrid = Number(state.ui?.grid) || DEFAULT_GRID;
  const initialSub = Number(state.ui?.gridSubdivisions) || DEFAULT_SUBDIVISIONS;
  const savedWs = loadStudioWorkspace();
  const wsStore = savedWs || {
    schema: 'netlab-studio-workspace/2' as const,
    activeTabId: 'tab-1',
    tabs: [{ id: 'tab-1', name: options.title || '主画布 1', doc: importDocFromCurrentScene(initialGrid, initialSub), updatedAt: Date.now() }],
  };
  let activeTab = wsStore.tabs.find((tb) => tb.id === wsStore.activeTabId) || wsStore.tabs[0];
  wsStore.activeTabId = activeTab.id;
  const doc = activeTab.doc;
  let persistTimer: ReturnType<typeof setTimeout> | null = null;
  const persistWorkspace = () => {
    activeTab.updatedAt = Date.now();
    if (persistTimer) clearTimeout(persistTimer);
    persistTimer = setTimeout(() => saveStudioWorkspace(wsStore), 180);
  };
  const studioClipboard: { devices: StudioDevice[]; junctions: StudioJunction[]; wires: StudioWire[]; texts: StudioText[] } = { devices: [], junctions: [], wires: [], texts: [] };
  const multiSel = { devices: new Set<string>(), junctions: new Set<string>(), texts: new Set<string>() };
  const undoStack: string[] = [];
  const redoStack: string[] = [];
  let tool: StudioTool = 'select';
  let selectedDevId: string | null = null;
  let selectedWireId: string | null = null;
  let selectedJunctionId: string | null = null;
  let selectedTextId: string | null = null;
  let zoom = 1;
  let pan: Pt = { x: 0, y: 0 };
  let cursorWorld: Pt = { x: 0, y: 0 };
  let spaceDown = false;
  let ctxMenuEl: HTMLDivElement | null = null;
  type DragState = | { kind: 'device'; devId: string; offsetX: number; offsetY: number } | { kind: 'junction'; junctionId: string; offsetX: number; offsetY: number } | { kind: 'text'; textId: string; offsetX: number; offsetY: number } | { kind: 'segment'; wireId: string; segIndex: number; horiz: boolean } | { kind: 'pan'; startClientX: number; startClientY: number; startPanX: number; startPanY: number } | { kind: 'marquee'; startPt: Pt; currentPt: Pt } | { kind: 'wire-draw'; fromNodeId: string; fromPin: string; startPt: Pt; currentPt: Pt; hoverTarget: { nodeId: string; pin: string; pt: Pt; wireId?: string } | null };
  let dragState: DragState | null = null;
  const step = () => effectiveGridStep(doc.grid, doc.subdivisions);
  const pushHistory = () => {
    undoStack.push(JSON.stringify(doc));
    if (undoStack.length > 60) undoStack.shift();
    redoStack.length = 0;
    persistWorkspace();
  };
  const restore = (raw: string) => {
    const parsed = JSON.parse(raw) as StudioDoc;
    doc.grid = parsed.grid || DEFAULT_GRID;
    doc.subdivisions = parsed.subdivisions || DEFAULT_SUBDIVISIONS;
    doc.snapEnabled = parsed.snapEnabled !== false;
    doc.showGrid = parsed.showGrid !== false;
    doc.junctions = parsed.junctions || [];
    doc.layers = parsed.layers || [];
    doc.devices = parsed.devices || [];
    doc.wires = parsed.wires || [];
    doc.texts = parsed.texts || [];
    rebuildLayers();
    render();
    refreshInspector();
  };
  const isEditable = (layerId: LayerId) => {
    const layer = doc.layers.find((l) => l.id === layerId);
    return !!layer && layer.visible && !layer.locked;
  };
  const isVisible = (layerId: LayerId) => !!doc.layers.find((l) => l.id === layerId)?.visible;
  const clearSelection = () => {
    selectedDevId = null;
    selectedWireId = null;
    selectedJunctionId = null;
    selectedTextId = null;
  };
  const closeContextMenu = () => {
    if (ctxMenuEl) {
      ctxMenuEl.remove();
      ctxMenuEl = null;
    }
  };
  const findEndpoint = (nodeId: string, pinName: string): { pt: Pt; n: Pt } | null => {
    const dev = doc.devices.find((d) => d.id === nodeId);
    if (dev) {
      const pin = dev.pins.find((p) => p.name === pinName) || dev.pins[0];
      return pin ? { pt: { x: pin.x, y: pin.y }, n: { x: pin.nx, y: pin.ny } } : null;
    }
    const jn = doc.junctions.find((j) => j.id === nodeId);
    if (jn) return { pt: { x: jn.x, y: jn.y }, n: { x: 0, y: 0 } };
    return null;
  };
  const updateWiresForNode = (nodeId: string) => {
    const s = step();
    for (const w of doc.wires) {
      if (w.fromNodeId !== nodeId && w.toNodeId !== nodeId) continue;
      const a = findEndpoint(w.fromNodeId, w.fromPin) || { pt: w.points[0], n: { x: 0, y: 0 } };
      const b = findEndpoint(w.toNodeId, w.toPin) || { pt: w.points[w.points.length - 1], n: { x: 0, y: 0 } };
      if (!w.manual) {
        w.points = routeWithStubs(a.pt, a.n, b.pt, b.n, s);
      } else if (w.points.length >= 2) {
        const pts = w.points.map((p) => ({ ...p }));
        pts[0] = { ...a.pt };
        pts[pts.length - 1] = { ...b.pt };
        w.points = normalisePoints(pts, false);
      }
    }
  };
  const findNearestWireEndpoint = (worldPt: Pt, excludeNodeId?: string, excludePin?: string): { nodeId: string; pin: string; pt: Pt; wireId?: string } | null => {
    const threshold = Math.max(8, step() * 0.9);
    let best: { d: number; nodeId: string; pin: string; pt: Pt } | null = null;
    for (const dev of doc.devices) {
      for (const p of dev.pins) {
        if (dev.id === excludeNodeId && p.name === excludePin) continue;
        const d = Math.hypot(p.x - worldPt.x, p.y - worldPt.y);
        if (d <= threshold && (!best || d < best.d)) {
          best = { d, nodeId: dev.id, pin: p.name, pt: { x: p.x, y: p.y } };
        }
      }
    }
    for (const jn of doc.junctions) {
      if (jn.id === excludeNodeId && !excludePin) continue;
      const d = Math.hypot(jn.x - worldPt.x, jn.y - worldPt.y);
      if (d <= threshold && (!best || d < best.d)) {
        best = { d, nodeId: jn.id, pin: '', pt: { x: jn.x, y: jn.y } };
      }
    }
    if (best) return { nodeId: best.nodeId, pin: best.pin, pt: best.pt };
    // 检测现有导线中间段，支持自动吸附并建立 T 型分支节点
    let bestSeg: { d: number; wireId: string; pt: Pt } | null = null;
    const segThreshold = Math.max(7, step() * 0.65);
    for (const w of doc.wires) {
      for (let i = 0; i < w.points.length - 1; i += 1) {
        const proj = projectPointToSegment(worldPt, w.points[i], w.points[i + 1]);
        if (proj.dist <= segThreshold && (!bestSeg || proj.dist < bestSeg.d)) {
          bestSeg = { d: proj.dist, wireId: w.id, pt: { x: snap(proj.pt.x, step()), y: snap(proj.pt.y, step()) } };
        }
      }
    }
    return bestSeg ? { nodeId: '', pin: '', pt: bestSeg.pt, wireId: bestSeg.wireId } : null;
  };
  const addDeviceAtWorld = (kind: string, wx: number, wy: number) => {
    if (!isEditable('symbols')) return;
    pushHistory();
    const s = step();
    const fb = FALLBACK_SYMBOLS[kind];
    const prefix = fb?.prefix || kind.slice(0, 1).toUpperCase() || 'U';
    const existing = doc.devices.filter((d) => d.kind === kind).length + 1;
    const temp = { kind, rotation: 0, mirror: '' as MirrorMode };
    const pos = snapDeviceByBestPin(temp, wx, wy, s, doc.snapEnabled, doc.grid);
    const dev: StudioDevice = {
      id: uid('dev'),
      kind,
      name: `${prefix}${existing}`,
      value: '',
      x: pos.x,
      y: pos.y,
      rotation: 0,
      mirror: '',
      pins: [],
      labelOffset: { x: 0, y: -26 },
      valueOffset: { x: 0, y: 28 },
    };
    dev.pins = computeDevicePins(dev, doc.grid);
    doc.devices.push(dev);
    clearSelection();
    selectedDevId = dev.id;
    render();
    refreshInspector();
  };
  const addJunctionAtWorld = (wx: number, wy: number, kind: 'junction' | 'ground' = 'junction'): StudioJunction => {
    pushHistory();
    const s = step();
    const pos = doc.snapEnabled ? { x: snap(wx, s), y: snap(wy, s) } : { x: wx, y: wy };
    const jn: StudioJunction = {
      id: uid(kind === 'ground' ? 'gnd' : 'junc'),
      name: kind === 'ground' ? 'GND' : `N${doc.junctions.length + 1}`,
      x: pos.x,
      y: pos.y,
      kind,
    };
    doc.junctions.push(jn);
    clearSelection();
    selectedJunctionId = jn.id;
    render();
    refreshInspector();
    return jn;
  };
  const insertJunctionOnWire = (wireId: string, wx: number, wy: number) => {
    const idx = doc.wires.findIndex((w) => w.id === wireId);
    if (idx < 0 || !isEditable('wires')) return;
    const wire = doc.wires[idx];
    pushHistory();
    const s = step();
    const jn: StudioJunction = {
      id: uid('junc'),
      name: `N${doc.junctions.length + 1}`,
      x: snap(wx, s),
      y: snap(wy, s),
      kind: 'junction',
    };
    doc.junctions.push(jn);
    const a = findEndpoint(wire.fromNodeId, wire.fromPin) || { pt: wire.points[0], n: { x: 0, y: 0 } };
    const b = findEndpoint(wire.toNodeId, wire.toPin) || { pt: wire.points[wire.points.length - 1], n: { x: 0, y: 0 } };
    const w1: StudioWire = {
      id: uid('wire'),
      fromNodeId: wire.fromNodeId,
      fromPin: wire.fromPin,
      toNodeId: jn.id,
      toPin: '',
      points: routeWithStubs(a.pt, a.n, { x: jn.x, y: jn.y }, { x: 0, y: 0 }, s),
      manual: false,
    };
    const w2: StudioWire = {
      id: uid('wire'),
      fromNodeId: jn.id,
      fromPin: '',
      toNodeId: wire.toNodeId,
      toPin: wire.toPin,
      points: routeWithStubs({ x: jn.x, y: jn.y }, { x: 0, y: 0 }, b.pt, b.n, s),
      manual: false,
    };
    doc.wires.splice(idx, 1, w1, w2);
    clearSelection();
    selectedJunctionId = jn.id;
    render();
    refreshInspector();
    options.notify?.(`已建立中心节点 ${jn.name} 并拆分导线`, 'ok');
  };
  const deleteSelected = () => {
    if (selectedDevId && isEditable('symbols')) {
      const id = selectedDevId;
      pushHistory();
      doc.devices = doc.devices.filter((d) => d.id !== id);
      doc.wires = doc.wires.filter((w) => w.fromNodeId !== id && w.toNodeId !== id);
      selectedDevId = null;
      render();
      refreshInspector();
    } else if (selectedWireId && isEditable('wires')) {
      const id = selectedWireId;
      pushHistory();
      doc.wires = doc.wires.filter((w) => w.id !== id);
      selectedWireId = null;
      render();
      refreshInspector();
    } else if (selectedJunctionId && isEditable('symbols')) {
      const id = selectedJunctionId;
      pushHistory();
      doc.junctions = doc.junctions.filter((j) => j.id !== id);
      doc.wires = doc.wires.filter((w) => w.fromNodeId !== id && w.toNodeId !== id);
      selectedJunctionId = null;
      render();
      refreshInspector();
    } else if (selectedTextId && isEditable('annotations')) {
      const id = selectedTextId;
      pushHistory();
      doc.texts = doc.texts.filter((t) => t.id !== id);
      selectedTextId = null;
      render();
      refreshInspector();
    }
  };
  const rotateSelected = () => {
    const dev = doc.devices.find((d) => d.id === selectedDevId);
    if (!dev || !isEditable('symbols')) return;
    pushHistory();
    dev.rotation = (dev.rotation + 90) % 360;
    const snapped = snapDeviceByBestPin(dev, dev.x, dev.y, step(), doc.snapEnabled, doc.grid);
    dev.x = snapped.x; dev.y = snapped.y;
    dev.pins = computeDevicePins(dev, doc.grid);
    updateWiresForNode(dev.id);
    render();
    refreshInspector();
  };
  const mirrorSelected = (axis: 'x' | 'y') => {
    const dev = doc.devices.find((d) => d.id === selectedDevId);
    if (!dev || !isEditable('symbols')) return;
    pushHistory();
    if (axis === 'x') {
      dev.mirror = dev.mirror === 'x' ? '' : dev.mirror === 'y' ? 'xy' : dev.mirror === 'xy' ? 'y' : 'x';
    } else {
      dev.mirror = dev.mirror === 'y' ? '' : dev.mirror === 'x' ? 'xy' : dev.mirror === 'xy' ? 'x' : 'y';
    }
    const snapped = snapDeviceByBestPin(dev, dev.x, dev.y, step(), doc.snapEnabled, doc.grid);
    dev.x = snapped.x; dev.y = snapped.y;
    dev.pins = computeDevicePins(dev, doc.grid);
    updateWiresForNode(dev.id);
    render();
    refreshInspector();
  };
  const fitView = () => {
    const rect = svg.getBoundingClientRect();
    const w = rect.width || 800;
    const h = rect.height || 520;
    const xs = doc.devices.flatMap((d) => d.pins.map((p) => p.x))
      .concat(doc.junctions.map((j) => j.x))
      .concat(doc.texts.map((t) => t.x));
    const ys = doc.devices.flatMap((d) => d.pins.map((p) => p.y))
      .concat(doc.junctions.map((j) => j.y))
      .concat(doc.texts.map((t) => t.y));
    if (!xs.length) {
      zoom = 1;
      pan = { x: w / 2, y: h / 2 };
      render();
      return;
    }
    const minX = Math.min(...xs) - 60;
    const maxX = Math.max(...xs) + 60;
    const minY = Math.min(...ys) - 60;
    const maxY = Math.max(...ys) + 60;
    const bw = Math.max(120, maxX - minX);
    const bh = Math.max(120, maxY - minY);
    zoom = Math.max(0.25, Math.min(2.5, Math.min(w / bw, h / bh) * 0.9));
    pan = {
      x: w / 2 - ((minX + maxX) / 2) * zoom,
      y: h / 2 - ((minY + maxY) / 2) * zoom,
    };
    render();
  };
  const root = div('schematic-studio');
  const header = div('studio-header');
  header.append(
    el('h3', null, '独立原理图编辑器（GB 所见即所得）'),
    el('span', 'studio-badge', '独立模式 · 零写回'),
  );
  const toolbar = div('studio-toolbar');
  const svg = document.createElementNS(SVG_NS, 'svg');
  svg.setAttribute('class', 'studio-svg-stage');
  svg.style.width = '100%';
  svg.style.height = '100%';
  svg.style.background = '#ffffff';
  svg.style.cursor = 'default';
  const sidePanel = div('schematic-studio-panel');
  const statusBar = div('studio-status-bar');
  const statusLeft = el('span', null, '');
  const statusRight = el('span', null, '');
  statusBar.append(statusLeft, statusRight);
  const statusEl = el('p', 'studio-status', '提示：空白处拖拽平移；滚轮缩放；引脚拖出连线；右键画布/元件/导线可快速添加或删除。');
  const toolButtons: Record<StudioTool, HTMLButtonElement> = {} as Record<StudioTool, HTMLButtonElement>;
  const setTool = (next: StudioTool) => {
    tool = next;
    (['select', 'wire', 'junction', 'text'] as StudioTool[]).forEach((t) => {
      toolButtons[t]?.classList.toggle('active', t === tool);
    });
    svg.style.cursor = tool === 'select' ? 'default' : 'crosshair';
    updateStatus();
  };
  toolButtons.select = button('选择 (V)', 'btn active', () => setTool('select'));
  toolButtons.wire = button('导线 (W)', 'btn', () => setTool('wire'));
  toolButtons.junction = button('中心节点 (J)', 'btn', () => setTool('junction'));
  toolButtons.text = button('文字 (T)', 'btn', () => setTool('text'));
  const gTools = div('studio-tool-group');
  gTools.append(toolButtons.select, toolButtons.wire, toolButtons.junction, toolButtons.text);
  const gHist = div('studio-tool-group');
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
  gHist.append(btnUndo, btnRedo);
  const gTransform = div('studio-tool-group');
  const btnRotate = button('旋转90° (R)', 'btn', rotateSelected);
  const btnFlipX = button('镜像X (H)', 'btn', () => mirrorSelected('x'));
  const btnFlipY = button('镜像Y', 'btn', () => mirrorSelected('y'));
  const btnDelete = button('删除 (Del)', 'btn danger', deleteSelected);
  gTransform.append(btnRotate, btnFlipX, btnFlipY, btnDelete);
  const gGrid = div('studio-tool-group');
  const subSelect = document.createElement('select');
  subSelect.className = 'studio-select';
  subSelect.title = '网格细分';
  [1, 2, 4, 5].forEach((n) => {
    const opt = document.createElement('option');
    opt.value = String(n);
    opt.textContent = `细分×${n} (${doc.grid / n})`;
    if (n === doc.subdivisions) opt.selected = true;
    subSelect.appendChild(opt);
  });
  subSelect.addEventListener('change', () => {
    doc.subdivisions = Number(subSelect.value) || DEFAULT_SUBDIVISIONS;
    render();
    updateStatus();
  });
  const btnSnapToggle = button('吸附:开', 'btn active', () => {
    doc.snapEnabled = !doc.snapEnabled;
    btnSnapToggle.textContent = doc.snapEnabled ? '吸附:开' : '吸附:关';
    btnSnapToggle.classList.toggle('active', doc.snapEnabled);
    updateStatus();
  });
  gGrid.append(subSelect, btnSnapToggle);
  const gView = div('studio-tool-group');
  const btnZoomOut = button('−', 'btn', () => { zoom = Math.max(0.25, zoom / 1.2); render(); });
  const btnZoomIn = button('+', 'btn', () => { zoom = Math.min(4, zoom * 1.2); render(); });
  const btnFit = button('适应画布', 'btn', fitView);
  gView.append(btnZoomOut, btnZoomIn, btnFit);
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
  const btnExportJson = button('导出 JSON', 'btn', () => {
    const blob = new Blob([JSON.stringify(doc, null, 2)], { type: 'application/json;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${options.title || 'schematic'}.studio.json`;
    a.click();
    URL.revokeObjectURL(url);
    options.notify?.('已导出原理图 JSON 快照', 'ok');
  });
  const gridSizeSelect = document.createElement('select');
  gridSizeSelect.className = 'studio-select';
  gridSizeSelect.title = '网格大小（元件引脚同步缩放）';
  [10, 16, 20, 24, 32, 40].forEach((gs) => {
    const opt = document.createElement('option');
    opt.value = String(gs);
    opt.textContent = `网格 ${gs}px`;
    if (gs === doc.grid) opt.selected = true;
    gridSizeSelect.appendChild(opt);
  });
  gridSizeSelect.addEventListener('change', () => {
    pushHistory();
    const oldGrid = doc.grid || DEFAULT_GRID;
    const newGrid = Math.max(5, Number(gridSizeSelect.value) || DEFAULT_GRID);
    const ratio = newGrid / oldGrid;
    doc.grid = newGrid;
    const ns = step();
    for (const d of doc.devices) {
      d.x = snap(d.x * ratio, ns); d.y = snap(d.y * ratio, ns);
      d.pins = computeDevicePins(d, doc.grid);
    }
    for (const j of doc.junctions) { j.x = snap(j.x * ratio, ns); j.y = snap(j.y * ratio, ns); }
    for (const w of doc.wires) {
      const a = findEndpoint(w.fromNodeId, w.fromPin) || { pt: { x: w.points[0].x * ratio, y: w.points[0].y * ratio }, n: { x: 0, y: 0 } };
      const b = findEndpoint(w.toNodeId, w.toPin) || { pt: { x: w.points[w.points.length - 1].x * ratio, y: w.points[w.points.length - 1].y * ratio }, n: { x: 0, y: 0 } };
      w.points = routeWithStubs(a.pt, a.n, b.pt, b.n, ns);
    }
    render(); refreshInspector(); updateStatus(); persistWorkspace();
    options.notify?.(`网格已调至 ${newGrid}px，引脚与导线已同步对齐`, 'ok');
  });
  gGrid.prepend(gridSizeSelect);

  const gEda = div('studio-tool-group');
  const btnEdaSugiyama = button('EDA分层布局', 'btn', () => {
    pushHistory();
    runStudioEdaLayout(doc, 'sugiyama');
    render(); fitView(); persistWorkspace();
    options.notify?.('已完成 EDA 分层自动布局（可 Ctrl+Z 撤回）', 'ok');
  });
  const btnEdaForce = button('EDA力导向', 'btn', () => {
    pushHistory();
    runStudioEdaLayout(doc, 'force');
    render(); fitView(); persistWorkspace();
    options.notify?.('已完成 EDA 力导向自动布局（可 Ctrl+Z 撤回）', 'ok');
  });
  gEda.append(btnEdaSugiyama, btnEdaForce);
  toolbar.append(gTools, gHist, gTransform, gGrid, gEda, gView, btnExportSvg, btnExportJson);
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
  const paletteBox = div('studio-palette');
  paletteBox.appendChild(el('h4', null, '图元库（电路/流程/控制/方框/神经网络）'));
  const catRow = div('studio-cat-row');
  catRow.style.cssText = 'display:flex;flex-wrap:wrap;gap:3px;margin-bottom:6px;';
  const renderPaletteCat = (cat: string) => {
    paletteGrid.replaceChildren();
    if (cat === 'circuit') {
      Object.entries(FALLBACK_SYMBOLS).forEach(([kind, def]) => {
        paletteGrid.appendChild(button(def.label, 'studio-palette-btn', () => {
          const rect = svg.getBoundingClientRect();
          addDeviceAtWorld(kind, ((rect.width || 600) / 2 - pan.x) / zoom, ((rect.height || 400) / 2 - pan.y) / zoom);
        }));
      });
      paletteGrid.append(btnAddJunc, btnAddGnd);
    } else {
      Object.entries(UNIVERSAL_SYMBOLS).filter(([, def]) => def.category === cat).forEach(([kind, def]) => {
        paletteGrid.appendChild(button(def.label, 'studio-palette-btn', () => {
          const rect = svg.getBoundingClientRect();
          addDeviceAtWorld(kind, ((rect.width || 600) / 2 - pan.x) / zoom, ((rect.height || 400) / 2 - pan.y) / zoom);
        }));
      });
    }
  };
  Object.entries(UNIVERSAL_CATEGORY_LABELS).forEach(([cat, label]) => {
    const cb = button(label, 'btn', () => renderPaletteCat(cat));
    cb.style.cssText = 'padding:2px 6px;font-size:11px;';
    catRow.appendChild(cb);
  });
  paletteBox.appendChild(catRow);
  const paletteGrid = div('studio-palette-grid');
  Object.entries(FALLBACK_SYMBOLS).forEach(([kind, def]) => {
    const btn = button(def.label, 'studio-palette-btn', () => {
      const rect = svg.getBoundingClientRect();
      const cx = ((rect.width || 600) / 2 - pan.x) / zoom;
      const cy = ((rect.height || 400) / 2 - pan.y) / zoom;
      addDeviceAtWorld(kind, cx, cy);
    });
    paletteGrid.appendChild(btn);
  });
  const btnAddJunc = button('● 中心节点', 'studio-palette-btn', () => {
    const rect = svg.getBoundingClientRect();
    const cx = ((rect.width || 600) / 2 - pan.x) / zoom;
    const cy = ((rect.height || 400) / 2 - pan.y) / zoom;
    addJunctionAtWorld(cx, cy, 'junction');
  });
  const btnAddGnd = button('⏚ 接地节点', 'studio-palette-btn', () => {
    const rect = svg.getBoundingClientRect();
    const cx = ((rect.width || 600) / 2 - pan.x) / zoom;
    const cy = ((rect.height || 400) / 2 - pan.y) / zoom;
    addJunctionAtWorld(cx, cy, 'ground');
  });
  paletteGrid.append(btnAddJunc, btnAddGnd);
  paletteBox.appendChild(paletteGrid);
  const inspectorBox = div('studio-inspector');
  const refreshInspector = () => {
    inspectorBox.replaceChildren(el('h4', null, '属性检查'));
    const dev = doc.devices.find((d) => d.id === selectedDevId);
    if (dev) {
      const nameInput = el('input', 'studio-input') as HTMLInputElement;
      nameInput.value = dev.name;
      nameInput.addEventListener('change', () => { pushHistory(); dev.name = nameInput.value.trim() || dev.name; render(); });
      const valInput = el('input', 'studio-input') as HTMLInputElement;
      valInput.placeholder = '参数值（如 10kΩ）';
      valInput.value = dev.value;
      valInput.addEventListener('change', () => { pushHistory(); dev.value = valInput.value.trim(); render(); });
      inspectorBox.append(
        el('div', null, `元件：${dev.kind} (${dev.x}, ${dev.y})`),
        nameInput,
        valInput,
        el('div', null, `旋转 ${dev.rotation}° · 镜像 ${dev.mirror || '无'}`),
        button('删除此元件', 'btn danger', deleteSelected),
      );
      return;
    }
    const jn = doc.junctions.find((j) => j.id === selectedJunctionId);
    if (jn) {
      inspectorBox.append(
        el('div', null, `节点：${jn.name} (${jn.x}, ${jn.y})`),
        button('删除此节点', 'btn danger', deleteSelected),
      );
      return;
    }
    const wire = doc.wires.find((w) => w.id === selectedWireId);
    if (wire) {
      inspectorBox.append(
        el('div', null, `导线：${wire.manual ? '手动走线' : '自动正交'}`),
        button('在导线中点建立中心节点', 'btn', () => {
          const mid = wire.points[Math.floor(wire.points.length / 2)] || wire.points[0];
          if (mid) insertJunctionOnWire(wire.id, mid.x, mid.y);
        }),
        button('删除此导线', 'btn danger', deleteSelected),
      );
      return;
    }
    const txt = doc.texts.find((t) => t.id === selectedTextId);
    if (txt) {
      const contentIn = el('input', 'studio-input') as HTMLInputElement;
      contentIn.value = txt.content;
      contentIn.addEventListener('change', () => { pushHistory(); txt.content = contentIn.value; render(); });
      inspectorBox.append(el('div', null, `文字 (${txt.x}, ${txt.y})`), contentIn, button('删除文字', 'btn danger', deleteSelected));
      return;
    }
    inspectorBox.append(el('div', 'studio-status', '未选中对象'));
  };
  const textInput = el('input', 'studio-input') as HTMLInputElement;
  textInput.placeholder = '输入标注文字（可拖动/双击编辑）';
  const btnAddText = button('添加文字', 'btn', () => {
    const content = textInput.value.trim();
    if (!content) return;
    pushHistory();
    const s = step();
    doc.texts.push({
      id: uid('txt'),
      content,
      x: snap(80 + doc.texts.length * 10, s),
      y: snap(80 + doc.texts.length * 24, s),
      fontSize: 14,
      color: '#a8541f',
    });
    textInput.value = '';
    render();
    refreshInspector();
  });
  sidePanel.append(layerBox, paletteBox, inspectorBox, el('h4', null, '自由文字标注'), textInput, btnAddText, statusEl);
  const canvasWrap = div('schematic-studio-canvas');
  canvasWrap.append(svg);
  const bodyWrap = div('schematic-studio-body');
  bodyWrap.append(canvasWrap, sidePanel);
  const tabBar = div('studio-tabbar');
  tabBar.style.cssText = 'display:flex;align-items:center;gap:6px;flex-wrap:wrap;padding:4px 8px;background:rgba(30,90,168,0.06);border:1px solid #cbd5e1;border-radius:8px;font-size:12px;';
  const rebuildTabs = () => {
    tabBar.replaceChildren();
    for (const tb of wsStore.tabs) {
      const b = button(tb.name, tb.id === wsStore.activeTabId ? 'btn active' : 'btn', () => {
        if (tb.id === wsStore.activeTabId) return;
        saveStudioWorkspace(wsStore);
        wsStore.activeTabId = tb.id;
        activeTab = tb;
        Object.assign(doc, tb.doc);
        clearSelection();
        rebuildLayers(); rebuildTabs(); render(); refreshInspector(); fitView();
      });
      b.style.padding = '2px 8px';
      tabBar.appendChild(b);
    }
    const btnNewTab = button('+ 新建画布', 'btn', () => {
      const name = window.prompt('输入新画布名称：', `画布 ${wsStore.tabs.length + 1}`);
      if (!name) return;
      const newTab = { id: uid('tab'), name: name.trim(), doc: { schema: 'netlab-studio-doc/1' as const, grid: doc.grid, subdivisions: doc.subdivisions, snapEnabled: true, showGrid: true, junctions: [], layers: JSON.parse(JSON.stringify(doc.layers)), devices: [], wires: [], texts: [] }, updatedAt: Date.now() };
      wsStore.tabs.push(newTab);
      wsStore.activeTabId = newTab.id;
      activeTab = newTab;
      Object.assign(doc, newTab.doc);
      clearSelection(); saveStudioWorkspace(wsStore);
      rebuildLayers(); rebuildTabs(); render(); refreshInspector();
    });
    const btnImportScene = button('从主场景同步', 'btn', () => {
      pushHistory();
      const fresh = importDocFromCurrentScene(doc.grid, doc.subdivisions);
      Object.assign(doc, fresh);
      render(); refreshInspector(); fitView(); persistWorkspace();
      options.notify?.('已按当前映射比例从主图网络同步', 'ok');
    });
    const btnDelTab = button('删画布', 'btn danger', () => {
      if (wsStore.tabs.length <= 1) { options.notify?.('至少保留一个画布', 'warn'); return; }
      wsStore.tabs = wsStore.tabs.filter((x) => x.id !== wsStore.activeTabId);
      activeTab = wsStore.tabs[0];
      wsStore.activeTabId = activeTab.id;
      Object.assign(doc, activeTab.doc);
      saveStudioWorkspace(wsStore);
      rebuildLayers(); rebuildTabs(); render(); refreshInspector();
    });
    btnNewTab.style.padding = '2px 8px';
    btnImportScene.style.padding = '2px 8px';
    btnDelTab.style.padding = '2px 8px';
    tabBar.append(btnNewTab, btnImportScene, btnDelTab);
  };
  rebuildTabs();
  root.append(header, tabBar, toolbar, bodyWrap, statusBar);
  const updateStatus = () => {
    const toolLabel = { select: '选择', wire: '导线连线', junction: '中心节点', text: '放置文字' }[tool];
    statusLeft.textContent = `工具: ${toolLabel}  |  坐标: (${Math.round(cursorWorld.x)}, ${Math.round(cursorWorld.y)})  |  网格步长: ${step()} (${doc.grid}÷${doc.subdivisions})  |  吸附: ${doc.snapEnabled ? '开' : '关'}`;
    statusRight.textContent = `缩放: ${Math.round(zoom * 100)}%  |  元件 ${doc.devices.length} · 节点 ${doc.junctions.length} · 导线 ${doc.wires.length}`;
  };
  const toWorld = (evt: { clientX: number; clientY: number }): Pt => {
    const rect = svg.getBoundingClientRect();
    return {
      x: (evt.clientX - rect.left - pan.x) / zoom,
      y: (evt.clientY - rect.top - pan.y) / zoom,
    };
  };
  const showContextMenu = (clientX: number, clientY: number, items: Array<{ label: string; danger?: boolean; sep?: boolean; title?: boolean; action?: () => void }>) => {
    closeContextMenu();
    const menu = div('studio-context-menu');
    for (const item of items) {
      if (item.sep) {
        menu.appendChild(div('studio-ctx-sep'));
        continue;
      }
      if (item.title) {
        menu.appendChild(el('div', 'studio-ctx-title', item.label));
        continue;
      }
      const btn = el('button', `studio-ctx-item${item.danger ? ' danger' : ''}`, item.label) as HTMLButtonElement;
      btn.type = 'button';
      btn.addEventListener('click', () => {
        closeContextMenu();
        item.action?.();
      });
      menu.appendChild(btn);
    }
    const maxW = (typeof window !== 'undefined' ? window.innerWidth : 1200) - 200;
    const maxH = (typeof window !== 'undefined' ? window.innerHeight : 800) - 280;
    menu.style.left = `${Math.max(8, Math.min(clientX, maxW))}px`;
    menu.style.top = `${Math.max(8, Math.min(clientY, maxH))}px`;
    document.body.appendChild(menu);
    ctxMenuEl = menu;
  };
  const onWindowPointerMove = (evt: PointerEvent) => {
    const w = toWorld(evt);
    const s = step();
    cursorWorld = doc.snapEnabled ? { x: snap(w.x, s), y: snap(w.y, s) } : w;
    if (!dragState) {
      updateStatus();
      return;
    }
    const active = dragState;
    if (active.kind === 'pan') {
      pan = {
        x: active.startPanX + (evt.clientX - active.startClientX),
        y: active.startPanY + (evt.clientY - active.startClientY),
      };
      render();
    } else if (active.kind === 'device') {
      const dev = doc.devices.find((d) => d.id === active.devId);
      if (!dev) return;
      const snapped = snapDeviceByBestPin(dev, w.x - active.offsetX, w.y - active.offsetY, s, doc.snapEnabled, doc.grid);
      dev.x = snapped.x; dev.y = snapped.y;
      dev.pins = computeDevicePins(dev, doc.grid);
      updateWiresForNode(dev.id);
      render();
    } else if (active.kind === 'junction') {
      const jn = doc.junctions.find((j) => j.id === active.junctionId);
      if (!jn) return;
      jn.x = doc.snapEnabled ? snap(w.x - active.offsetX, s) : w.x - active.offsetX;
      jn.y = doc.snapEnabled ? snap(w.y - active.offsetY, s) : w.y - active.offsetY;
      updateWiresForNode(jn.id);
      render();
    } else if (active.kind === 'text') {
      const t = doc.texts.find((item) => item.id === active.textId);
      if (!t) return;
      t.x = doc.snapEnabled ? snap(w.x - active.offsetX, s) : w.x - active.offsetX;
      t.y = doc.snapEnabled ? snap(w.y - active.offsetY, s) : w.y - active.offsetY;
      render();
    } else if (active.kind === 'segment') {
      const wire = doc.wires.find((item) => item.id === active.wireId);
      if (!wire) return;
      const idx = active.segIndex;
      const a = wire.points[idx];
      const b = wire.points[idx + 1];
      if (!a || !b) return;
      if (active.horiz) {
        const ny = doc.snapEnabled ? snap(w.y, s) : w.y;
        wire.points[idx] = { x: a.x, y: ny };
        wire.points[idx + 1] = { x: b.x, y: ny };
      } else {
        const nx = doc.snapEnabled ? snap(w.x, s) : w.x;
        wire.points[idx] = { x: nx, y: a.y };
        wire.points[idx + 1] = { x: nx, y: b.y };
      }
      wire.manual = true;
      render();
    } else if (active.kind === 'marquee') {
      active.currentPt = w;
      render();
    } else if (active.kind === 'wire-draw') {
      const hover = findNearestWireEndpoint(w, active.fromNodeId, active.fromPin);
      active.hoverTarget = hover;
      active.currentPt = hover ? hover.pt : (doc.snapEnabled ? { x: snap(w.x, s), y: snap(w.y, s) } : w);
      render();
    }
    updateStatus();
  };
  const onWindowPointerUp = () => {
    const active = dragState;
    dragState = null;
    if (active && active.kind === 'marquee') {
      const minX = Math.min(active.startPt.x, active.currentPt.x);
      const maxX = Math.max(active.startPt.x, active.currentPt.x);
      const minY = Math.min(active.startPt.y, active.currentPt.y);
      const maxY = Math.max(active.startPt.y, active.currentPt.y);
      multiSel.devices.clear(); multiSel.junctions.clear(); multiSel.texts.clear();
      for (const d of doc.devices) {
        if (d.x >= minX && d.x <= maxX && d.y >= minY && d.y <= maxY) {
          multiSel.devices.add(d.id);
          if (!selectedDevId) selectedDevId = d.id;
        }
      }
      for (const j of doc.junctions) {
        if (j.x >= minX && j.x <= maxX && j.y >= minY && j.y <= maxY) multiSel.junctions.add(j.id);
      }
      for (const x of doc.texts) {
        if (x.x >= minX && x.x <= maxX && x.y >= minY && x.y <= maxY) multiSel.texts.add(x.id);
      }
      const total = multiSel.devices.size + multiSel.junctions.size + multiSel.texts.size;
      if (total > 0) options.notify?.(`已框选 ${total} 项（可 Ctrl+C 复制 / Ctrl+X 剪切）`, 'ok');
      render(); refreshInspector();
      return;
    }
    if (active && active.kind === 'wire-draw') {
      if (active.hoverTarget) {
        pushHistory();
        const s = step();
        let targetNodeId = active.hoverTarget.nodeId;
        let targetPin = active.hoverTarget.pin;
        if (active.hoverTarget.wireId) {
          insertJunctionOnWire(active.hoverTarget.wireId, active.hoverTarget.pt.x, active.hoverTarget.pt.y);
          targetNodeId = selectedJunctionId || '';
          targetPin = '';
        }
        if (targetNodeId) {
          const a = findEndpoint(active.fromNodeId, active.fromPin) || { pt: active.startPt, n: { x: 0, y: 0 } };
          const b = findEndpoint(targetNodeId, targetPin) || { pt: active.hoverTarget.pt, n: { x: 0, y: 0 } };
          doc.wires.push({
            id: uid('wire'),
            fromNodeId: active.fromNodeId,
            fromPin: active.fromPin,
            toNodeId: targetNodeId,
            toPin: targetPin,
            points: routeWithStubs(a.pt, a.n, b.pt, b.n, s),
            manual: false,
          });
          options.notify?.(active.hoverTarget.wireId ? '已自动创建 T 型分支节点并连接' : '已连接新导线', 'ok');
          persistWorkspace();
        }
      }
      render();
      refreshInspector();
    }
  };
  const onWindowKeyDown = (evt: KeyboardEvent) => {
    if (!document.body.contains(root)) {
      cleanup();
      return;
    }
    const target = evt.target as HTMLElement | null;
    if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT')) return;
    if (evt.code === 'Space') { spaceDown = true; svg.style.cursor = 'grab'; return; }
    if ((evt.ctrlKey || evt.metaKey) && evt.key.toLowerCase() === 'z') {
      evt.preventDefault();
      if (evt.shiftKey) btnRedo.click(); else btnUndo.click();
      return;
    }
    if ((evt.ctrlKey || evt.metaKey) && evt.key.toLowerCase() === 'c') {
      const selDevs = doc.devices.filter((d) => d.id === selectedDevId || multiSel.devices.has(d.id));
      const selJns = doc.junctions.filter((j) => j.id === selectedJunctionId || multiSel.junctions.has(j.id));
      const selTxts = doc.texts.filter((x) => x.id === selectedTextId || multiSel.texts.has(x.id));
      const nodeSet = new Set([...selDevs.map((d) => d.id), ...selJns.map((j) => j.id)]);
      const selWires = doc.wires.filter((w) => nodeSet.has(w.fromNodeId) && nodeSet.has(w.toNodeId));
      studioClipboard.devices = JSON.parse(JSON.stringify(selDevs));
      studioClipboard.junctions = JSON.parse(JSON.stringify(selJns));
      studioClipboard.wires = JSON.parse(JSON.stringify(selWires));
      studioClipboard.texts = JSON.parse(JSON.stringify(selTxts));
      options.notify?.(`已复制 ${selDevs.length + selJns.length + selTxts.length} 项`, 'ok');
      return;
    }
    if ((evt.ctrlKey || evt.metaKey) && evt.key.toLowerCase() === 'x') {
      const selDevs = doc.devices.filter((d) => d.id === selectedDevId || multiSel.devices.has(d.id));
      const selJns = doc.junctions.filter((j) => j.id === selectedJunctionId || multiSel.junctions.has(j.id));
      const selTxts = doc.texts.filter((x) => x.id === selectedTextId || multiSel.texts.has(x.id));
      if (!selDevs.length && !selJns.length && !selTxts.length) return;
      pushHistory();
      const nodeSet = new Set([...selDevs.map((d) => d.id), ...selJns.map((j) => j.id)]);
      const selWires = doc.wires.filter((w) => nodeSet.has(w.fromNodeId) && nodeSet.has(w.toNodeId));
      studioClipboard.devices = JSON.parse(JSON.stringify(selDevs));
      studioClipboard.junctions = JSON.parse(JSON.stringify(selJns));
      studioClipboard.wires = JSON.parse(JSON.stringify(selWires));
      studioClipboard.texts = JSON.parse(JSON.stringify(selTxts));
      doc.devices = doc.devices.filter((d) => !nodeSet.has(d.id));
      doc.junctions = doc.junctions.filter((j) => !nodeSet.has(j.id));
      doc.wires = doc.wires.filter((w) => !nodeSet.has(w.fromNodeId) && !nodeSet.has(w.toNodeId));
      const txtSet = new Set(selTxts.map((x) => x.id));
      doc.texts = doc.texts.filter((x) => !txtSet.has(x.id));
      clearSelection();
      multiSel.devices.clear(); multiSel.junctions.clear(); multiSel.texts.clear();
      render(); refreshInspector(); persistWorkspace();
      options.notify?.(`已剪切 ${selDevs.length + selJns.length + selTxts.length} 项`, 'ok');
      return;
    }
    if ((evt.ctrlKey || evt.metaKey) && evt.key.toLowerCase() === 'v') {
      if (!studioClipboard.devices.length && !studioClipboard.junctions.length && !studioClipboard.texts.length) return;
      pushHistory();
      const s = step();
      const off = s * 2;
      const idMap = new Map();
      multiSel.devices.clear(); multiSel.junctions.clear(); multiSel.texts.clear();
      for (const orig of studioClipboard.devices) {
        const nid = uid('dev'); idMap.set(orig.id, nid);
        const cloneDev = JSON.parse(JSON.stringify(orig));
        cloneDev.id = nid; cloneDev.name = `${orig.name}_copy`;
        cloneDev.x = snap(orig.x + off, s); cloneDev.y = snap(orig.y + off, s);
        cloneDev.pins = computeDevicePins(cloneDev, doc.grid);
        doc.devices.push(cloneDev); multiSel.devices.add(nid); selectedDevId = nid;
      }
      for (const orig of studioClipboard.junctions) {
        const nid = uid('junc'); idMap.set(orig.id, nid);
        const cloneJn = JSON.parse(JSON.stringify(orig));
        cloneJn.id = nid; cloneJn.x = snap(orig.x + off, s); cloneJn.y = snap(orig.y + off, s);
        doc.junctions.push(cloneJn); multiSel.junctions.add(nid);
      }
      for (const orig of studioClipboard.wires) {
        const fn2 = idMap.get(orig.fromNodeId); const tn2 = idMap.get(orig.toNodeId);
        if (!fn2 || !tn2) continue;
        doc.wires.push({ id: uid('wire'), fromNodeId: fn2, fromPin: orig.fromPin, toNodeId: tn2, toPin: orig.toPin, points: orig.points.map((p) => ({ x: p.x + off, y: p.y + off })), manual: orig.manual });
      }
      for (const orig of studioClipboard.texts) {
        const nid = uid('txt');
        doc.texts.push({ id: nid, content: orig.content, x: snap(orig.x + off, s), y: snap(orig.y + off, s), fontSize: orig.fontSize, color: orig.color });
        multiSel.texts.add(nid);
      }
      render(); refreshInspector(); persistWorkspace();
      options.notify?.('已粘贴选中元素', 'ok');
      return;
    }
    if ((evt.ctrlKey || evt.metaKey) && evt.key.toLowerCase() === 'y') {
      evt.preventDefault();
      btnRedo.click();
      return;
    }
    const k = evt.key.toLowerCase();
    if (k === 'escape') { closeContextMenu(); dragState = null; setTool('select'); render(); }
    else if (k === 'v') setTool('select');
    else if (k === 'w') setTool('wire');
    else if (k === 'j') setTool('junction');
    else if (k === 't') setTool('text');
    else if (k === 'r') rotateSelected();
    else if (k === 'h') mirrorSelected('x');
    else if (k === 'g') btnSnapToggle.click();
    else if (k === 'delete' || k === 'backspace') { evt.preventDefault(); deleteSelected(); }
  };
  const onWindowKeyUp = (evt: KeyboardEvent) => {
    if (evt.code === 'Space') { spaceDown = false; svg.style.cursor = tool === 'select' ? 'default' : 'crosshair'; }
  };
  const cleanup = () => {
    saveStudioWorkspace(wsStore);
    window.removeEventListener('pointermove', onWindowPointerMove);
    window.removeEventListener('pointerup', onWindowPointerUp);
    window.removeEventListener('keydown', onWindowKeyDown);
    window.removeEventListener('keyup', onWindowKeyUp);
    window.removeEventListener('click', closeContextMenu);
    closeContextMenu();
  };
  window.addEventListener('pointermove', onWindowPointerMove);
  window.addEventListener('pointerup', onWindowPointerUp);
  window.addEventListener('keydown', onWindowKeyDown);
  window.addEventListener('keyup', onWindowKeyUp);
  window.addEventListener('click', closeContextMenu);
  svg.addEventListener('wheel', (evt) => {
    evt.preventDefault();
    const rect = svg.getBoundingClientRect();
    const mx = evt.clientX - rect.left;
    const my = evt.clientY - rect.top;
    const wx = (mx - pan.x) / zoom;
    const wy = (my - pan.y) / zoom;
    const factor = evt.deltaY < 0 ? 1.15 : 1 / 1.15;
    zoom = Math.max(0.25, Math.min(4, zoom * factor));
    pan = { x: mx - wx * zoom, y: my - wy * zoom };
    render();
    updateStatus();
  }, { passive: false });
  svg.addEventListener('pointerdown', (evt) => {
    closeContextMenu();
    if (evt.button === 1 || (evt.button === 0 && spaceDown)) {
      evt.preventDefault();
      dragState = { kind: 'pan', startClientX: evt.clientX, startClientY: evt.clientY, startPanX: pan.x, startPanY: pan.y };
      return;
    }
    if (evt.button !== 0) return;
    const w = toWorld(evt);
    if (tool === 'junction') {
      addJunctionAtWorld(w.x, w.y, 'junction');
      return;
    }
    if (tool === 'text') {
      const content = window.prompt('请输入标注文字：', '');
      if (content && content.trim()) {
        pushHistory();
        const s = step();
        doc.texts.push({
          id: uid('txt'),
          content: content.trim(),
          x: doc.snapEnabled ? snap(w.x, s) : w.x,
          y: doc.snapEnabled ? snap(w.y, s) : w.y,
          fontSize: 14,
          color: '#a8541f',
        });
        render();
      }
      return;
    }
    clearSelection();
    refreshInspector();
    if (tool === 'select' && evt.shiftKey) {
      dragState = { kind: 'marquee', startPt: w, currentPt: w };
    } else {
      dragState = { kind: 'pan', startClientX: evt.clientX, startClientY: evt.clientY, startPanX: pan.x, startPanY: pan.y };
    }
    render();
  });
  const renderKit = createStudioRenderKit({
    doc,
    step,
    isVisible,
    get selectedWireId() { return selectedWireId; },
    set selectedWireId(v) { selectedWireId = v; },
    get selectedDevId() { return selectedDevId; },
    set selectedDevId(v) { selectedDevId = v; },
    get selectedJunctionId() { return selectedJunctionId; },
    set selectedJunctionId(v) { selectedJunctionId = v; },
    get selectedTextId() { return selectedTextId; },
    set selectedTextId(v) { selectedTextId = v; },
    get dragState() { return dragState; },
    set dragState(v) { dragState = v; },
    svg,
    get zoom() { return zoom; },
    get pan() { return pan; },
    get spaceDown() { return spaceDown; },
    get tool() { return tool; },
    toWorld,
    clearSelection,
    closeContextMenu,
    findEndpoint,
    isEditable,
    pushHistory,
    refreshInspector,
    updateStatus,
  });
  const { renderPrimitives, buildGridMarkup, buildContentMarkup, buildCleanExportSvg, render } = renderKit;
  installStudioContextMenu({
    svg, doc, toWorld, clearSelection,
    get selectedDevId() { return selectedDevId; },
    set selectedDevId(v) { selectedDevId = v; },
    get selectedWireId() { return selectedWireId; },
    set selectedWireId(v) { selectedWireId = v; },
    get selectedJunctionId() { return selectedJunctionId; },
    set selectedJunctionId(v) { selectedJunctionId = v; },
    get selectedTextId() { return selectedTextId; },
    set selectedTextId(v) { selectedTextId = v; },
    render, refreshInspector, rotateSelected, mirrorSelected, addDeviceAtWorld, deleteSelected,
    showContextMenu, insertJunctionOnWire, pushHistory, addJunctionAtWorld, fitView, step, snap,
  });
  if (doc.devices.length || doc.junctions.length) {
    const allPts = [
      ...doc.devices.map((d) => ({ x: d.x, y: d.y })),
      ...doc.junctions.map((j) => ({ x: j.x, y: j.y })),
    ];
    const cx = allPts.reduce((s, p) => s + p.x, 0) / allPts.length;
    const cy = allPts.reduce((s, p) => s + p.y, 0) / allPts.length;
    pan = { x: 360 - cx, y: 240 - cy };
  }
  rebuildLayers();
  refreshInspector();
  render();
  ui.modalCard.className = 'modal-card schematic-studio-modal';
  ui.modalCard.replaceChildren(root);
  ui.modal.classList.remove('hidden');
}
