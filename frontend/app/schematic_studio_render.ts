import { gbSymbolSpec } from './gb_symbols.js';
import { orthogonalPoints } from './wire_route.js';
import { FALLBACK_SYMBOLS, SVG_NS, escapeXml, isOnGrid, lookupSymbolDef, gridPinScale } from './schematic_studio_core.js';
import type { LayerId, StudioTool, Pt, StudioDevice, StudioDoc, StudioWire, StudioText, StudioJunction, StudioPin } from './schematic_studio_core.js';

export type StudioRenderDragState =
  | { kind: 'device'; devId: string; offsetX: number; offsetY: number }
  | { kind: 'junction'; junctionId: string; offsetX: number; offsetY: number }
  | { kind: 'text'; textId: string; offsetX: number; offsetY: number }
  | { kind: 'segment'; wireId: string; segIndex: number; horiz: boolean }
  | { kind: 'pan'; startClientX: number; startClientY: number; startPanX: number; startPanY: number }
  | { kind: 'wire-draw'; fromNodeId: string; fromPin: string; startPt: { x: number; y: number }; currentPt: { x: number; y: number }; hoverTarget: { nodeId: string; pin: string; pt: { x: number; y: number }; wireId?: string } | null }
  | { kind: 'marquee'; startPt: Pt; currentPt: Pt };

export interface StudioRenderContext {
  doc: StudioDoc;
  step: () => number;
  isVisible: (layerId: LayerId) => boolean;
  selectedWireId: string | null;
  selectedDevId: string | null;
  selectedJunctionId: string | null;
  selectedTextId: string | null;
  dragState: StudioRenderDragState | null;
  svg: SVGSVGElement;
  zoom: number;
  pan: Pt;
  spaceDown: boolean;
  tool: StudioTool;
  toWorld: (evt: { clientX: number; clientY: number }) => Pt;
  clearSelection: () => void;
  closeContextMenu: () => void;
  findEndpoint: (nodeId: string, pinName: string) => { pt: Pt; n: Pt } | null;
  isEditable: (layerId: LayerId) => boolean;
  pushHistory: () => void;
  refreshInspector: () => void;
  updateStatus: () => void;
}

export function createStudioRenderKit(ctx: StudioRenderContext) {
  const { doc, step, isVisible } = ctx;
  const renderPrimitives = (dev: StudioDevice): string => {
    const spec = gbSymbolSpec(dev.kind);
    const prims = spec?.variants?.gb?.primitives || [];
    const fx = dev.mirror.includes('x') ? -1 : 1;
    const fy = dev.mirror.includes('y') ? -1 : 1;
    let inner = '';
    if (prims.length) {
      inner = prims.map((p) => {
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
    } else {
      const sym = lookupSymbolDef(dev.kind);
      if (sym) {
        inner = sym.svg;
      } else {
        inner = '<rect x="-18" y="-12" width="36" height="24" fill="none" stroke="currentColor" stroke-width="1.6"/>';
      }
    }
    // 严格先 mirror 后 rotate，与 Canvas 和后端统一
    const gScale = gridPinScale(doc.grid);
    return `<g transform="translate(${dev.x},${dev.y}) rotate(${dev.rotation}) scale(${fx * gScale},${-fy * gScale})">${inner}</g>`;
  };

  const buildGridMarkup = (): string => {
    const g = doc.grid;
    const s = step();
    const minorDots: string[] = [];
    const stepsPerMajor = Math.max(1, Math.min(20, Math.round(g / s)));
    for (let ix = 0; ix < stepsPerMajor; ix += 1) {
      for (let iy = 0; iy < stepsPerMajor; iy += 1) {
        if (ix === 0 && iy === 0) continue;
        minorDots.push(`<circle cx="${ix * s}" cy="${iy * s}" r="0.95" fill="#94a3b8" opacity="0.65"/>`);
      }
    }
    return `
      <defs>
        <pattern id="studio-subgrid" width="${s}" height="${s}" patternUnits="userSpaceOnUse">
          <path d="M ${s} 0 L 0 0 0 ${s}" fill="none" stroke="#eef2f6" stroke-width="0.6"/>
        </pattern>
        <pattern id="studio-grid" width="${g}" height="${g}" patternUnits="userSpaceOnUse">
          <rect width="${g}" height="${g}" fill="url(#studio-subgrid)"/>
          <path d="M ${g} 0 L 0 0 0 ${g}" fill="none" stroke="#cbd5e1" stroke-width="0.9"/>
          ${minorDots.join('')}
          <circle cx="0" cy="0" r="1.9" fill="#475569"/>
        </pattern>
      </defs>
      <rect x="-4000" y="-4000" width="8000" height="8000" fill="url(#studio-grid)"/>
      <line x1="-4000" y1="0" x2="4000" y2="0" stroke="#93c5fd" stroke-width="0.8" stroke-dasharray="4 4"/>
      <line x1="0" y1="-4000" x2="0" y2="4000" stroke="#93c5fd" stroke-width="0.8" stroke-dasharray="4 4"/>
    `;
  };

  const buildContentMarkup = (includeInteractive: boolean): string => {
    const parts: string[] = [];
    if (includeInteractive && doc.showGrid && isVisible('frame')) {
      parts.push(buildGridMarkup());
    }
    if (isVisible('wires')) {
      for (const w of doc.wires) {
        const isSel = w.id === ctx.selectedWireId;
        const color = isSel ? '#2563eb' : '#111827';
        for (let i = 0; i < w.points.length - 1; i++) {
          const a = w.points[i];
          const b = w.points[i + 1];
          parts.push(`<line data-wire-id="${w.id}" data-seg="${i}" x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}" stroke="${color}" stroke-width="${isSel ? 2.4 : 1.6}" stroke-linecap="round"/>`);
          if (includeInteractive) {
            // 加宽隐形命中区，方便拖动/右键导线
            parts.push(`<line data-wire-hit-id="${w.id}" data-seg="${i}" x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}" stroke="transparent" stroke-width="14" style="cursor:ns-resize"/>`);
          }
        }
      }
    }
    if (isVisible('symbols')) {
      for (const dev of doc.devices) {
        const isSel = dev.id === ctx.selectedDevId;
        const color = isSel ? '#2563eb' : '#111827';
        parts.push(`<g data-dev-id="${dev.id}" style="color:${color};cursor:move">${renderPrimitives(dev)}<rect x="${dev.x - 24}" y="${dev.y - 24}" width="48" height="48" fill="transparent"/>${isSel ? `<rect x="${dev.x - 26}" y="${dev.y - 26}" width="52" height="52" fill="none" stroke="#2563eb" stroke-width="1" stroke-dasharray="3 2" rx="4"/>` : ''}</g>`);
        if (includeInteractive) {
          for (const p of dev.pins) {
            const aligned = isOnGrid(p.x, step()) && isOnGrid(p.y, step());
            const dotColor = aligned ? '#059669' : '#d97706';
            parts.push(`<circle data-pin-node="${dev.id}" data-pin-name="${escapeXml(p.name)}" cx="${p.x}" cy="${p.y}" r="3.4" fill="#ffffff" stroke="${dotColor}" stroke-width="1.5" style="cursor:crosshair"><title>${escapeXml(dev.name)}.${escapeXml(p.name)} (${p.x},${p.y})</title></circle>`);
          }
        }
      }
      // 中心节点与接地节点
      const degreeMap = new Map<string, number>();
      for (const w of doc.wires) {
        degreeMap.set(w.fromNodeId, (degreeMap.get(w.fromNodeId) || 0) + 1);
        degreeMap.set(w.toNodeId, (degreeMap.get(w.toNodeId) || 0) + 1);
      }
      for (const jn of doc.junctions) {
        const isSel = jn.id === ctx.selectedJunctionId;
        const deg = degreeMap.get(jn.id) || 0;
        if (jn.kind === 'ground') {
          const c = isSel ? '#2563eb' : '#111827';
          parts.push(`<g data-junction-id="${jn.id}" style="cursor:move;color:${c}"><line x1="${jn.x}" y1="${jn.y}" x2="${jn.x}" y2="${jn.y + 8}" stroke="${c}" stroke-width="1.6"/><line x1="${jn.x - 9}" y1="${jn.y + 8}" x2="${jn.x + 9}" y2="${jn.y + 8}" stroke="${c}" stroke-width="1.8"/><line x1="${jn.x - 6}" y1="${jn.y + 12}" x2="${jn.x + 6}" y2="${jn.y + 12}" stroke="${c}" stroke-width="1.5"/><line x1="${jn.x - 3}" y1="${jn.y + 16}" x2="${jn.x + 3}" y2="${jn.y + 16}" stroke="${c}" stroke-width="1.3"/><circle cx="${jn.x}" cy="${jn.y}" r="4" fill="#fff" stroke="${c}" stroke-width="1.5"/></g>`);
        } else {
          const fill = isSel ? '#2563eb' : deg >= 2 ? '#111827' : '#ffffff';
          const stroke = isSel ? '#2563eb' : '#111827';
          parts.push(`<circle data-junction-id="${jn.id}" cx="${jn.x}" cy="${jn.y}" r="4.5" fill="${fill}" stroke="${stroke}" stroke-width="1.8" style="cursor:move"><title>${escapeXml(jn.name)} (${jn.x},${jn.y})</title></circle>`);
        }
      }
    }
    if (includeInteractive && ctx.dragState?.kind === 'marquee') {
      const mx = Math.min(ctx.dragState.startPt.x, ctx.dragState.currentPt.x);
      const my = Math.min(ctx.dragState.startPt.y, ctx.dragState.currentPt.y);
      const mw = Math.abs(ctx.dragState.currentPt.x - ctx.dragState.startPt.x);
      const mh = Math.abs(ctx.dragState.currentPt.y - ctx.dragState.startPt.y);
      parts.push(`<rect x="${mx}" y="${my}" width="${mw}" height="${mh}" fill="rgba(30,90,168,0.12)" stroke="#1e5aa8" stroke-width="1.2" stroke-dasharray="4 3" pointer-events="none"/>`);
    }
    if (includeInteractive && ctx.dragState?.kind === 'wire-draw') {
      const pts = orthogonalPoints(ctx.dragState.startPt, ctx.dragState.currentPt);
      const dStr = pts.map((p) => `${p.x},${p.y}`).join(' ');
      parts.push(`<polyline points="${dStr}" fill="none" stroke="#2563eb" stroke-width="1.8" stroke-dasharray="5 3" pointer-events="none"/>`);
      if (ctx.dragState.hoverTarget) {
        parts.push(`<circle cx="${ctx.dragState.hoverTarget.pt.x}" cy="${ctx.dragState.hoverTarget.pt.y}" r="7" fill="none" stroke="#2563eb" stroke-width="2" pointer-events="none"/>`);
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
        const isSel = t.id === ctx.selectedTextId;
        parts.push(`<text data-text-id="${t.id}" x="${t.x}" y="${t.y}" font-size="${t.fontSize}" fill="${isSel ? '#2563eb' : t.color}" style="cursor:move">${escapeXml(t.content)}</text>`);
      }
    }
    return parts.join('');
  };

  const buildCleanExportSvg = (): string => {
    const xs = doc.devices.flatMap((d) => d.pins.map((p) => p.x))
      .concat(doc.junctions.map((j) => j.x))
      .concat(doc.texts.map((t) => t.x));
    const ys = doc.devices.flatMap((d) => d.pins.map((p) => p.y))
      .concat(doc.junctions.map((j) => j.y))
      .concat(doc.texts.map((t) => t.y));
    const minX = (xs.length ? Math.min(...xs) : 0) - 60;
    const minY = (ys.length ? Math.min(...ys) : 0) - 60;
    const maxX = (xs.length ? Math.max(...xs) : 400) + 60;
    const maxY = (ys.length ? Math.max(...ys) : 300) + 60;
    return `<svg xmlns="${SVG_NS}" viewBox="${minX} ${minY} ${maxX - minX} ${maxY - minY}" width="${maxX - minX}" height="${maxY - minY}">${buildContentMarkup(false)}</svg>`;
  };

  const render = () => {
    ctx.svg.innerHTML = `<g transform="translate(${ctx.pan.x},${ctx.pan.y}) scale(${ctx.zoom})">${buildContentMarkup(true)}</g>`;

    // 引脚直接拖拽连线
    ctx.svg.querySelectorAll<SVGElement>('[data-pin-node]').forEach((elNode) => {
      elNode.addEventListener('pointerdown', (evt) => {
        if (!ctx.isEditable('wires')) return;
        evt.stopPropagation();
        const nodeId = elNode.getAttribute('data-pin-node')!;
        const pinName = elNode.getAttribute('data-pin-name') || '';
        const ep = ctx.findEndpoint(nodeId, pinName);
        if (!ep) return;
        ctx.dragState = { kind: 'wire-draw', fromNodeId: nodeId, fromPin: pinName, startPt: ep.pt, currentPt: ep.pt, hoverTarget: null };
        render();
      });
    });

    ctx.svg.querySelectorAll<SVGElement>('[data-dev-id]').forEach((elNode) => {
      elNode.addEventListener('pointerdown', (evt) => {
        if ((evt as PointerEvent).button !== 0 || ctx.spaceDown || !ctx.isEditable('symbols')) return;
        evt.stopPropagation();
        ctx.closeContextMenu();
        const devId = elNode.getAttribute('data-dev-id')!;
        const dev = doc.devices.find((d) => d.id === devId);
        if (!dev) return;
        ctx.clearSelection();
        ctx.selectedDevId = devId;
        ctx.pushHistory();
        const w = ctx.toWorld(evt as PointerEvent);
        ctx.dragState = { kind: 'device', devId, offsetX: w.x - dev.x, offsetY: w.y - dev.y };
        render();
        ctx.refreshInspector();
      });
    });

    ctx.svg.querySelectorAll<SVGElement>('[data-junction-id]').forEach((elNode) => {
      elNode.addEventListener('pointerdown', (evt) => {
        if ((evt as PointerEvent).button !== 0 || ctx.spaceDown) return;
        evt.stopPropagation();
        ctx.closeContextMenu();
        const jnId = elNode.getAttribute('data-junction-id')!;
        const jn = doc.junctions.find((j) => j.id === jnId);
        if (!jn) return;
        if (ctx.tool === 'wire') {
          ctx.dragState = { kind: 'wire-draw', fromNodeId: jn.id, fromPin: '', startPt: { x: jn.x, y: jn.y }, currentPt: { x: jn.x, y: jn.y }, hoverTarget: null };
          render();
          return;
        }
        ctx.clearSelection();
        ctx.selectedJunctionId = jnId;
        ctx.pushHistory();
        const w = ctx.toWorld(evt as PointerEvent);
        ctx.dragState = { kind: 'junction', junctionId: jnId, offsetX: w.x - jn.x, offsetY: w.y - jn.y };
        render();
        ctx.refreshInspector();
      });
    });

    ctx.svg.querySelectorAll<SVGElement>('[data-text-id]').forEach((elNode) => {
      elNode.addEventListener('pointerdown', (evt) => {
        if ((evt as PointerEvent).button !== 0 || ctx.spaceDown || !ctx.isEditable('annotations')) return;
        evt.stopPropagation();
        ctx.closeContextMenu();
        const textId = elNode.getAttribute('data-text-id')!;
        const t = doc.texts.find((item) => item.id === textId);
        if (!t) return;
        ctx.clearSelection();
        ctx.selectedTextId = textId;
        ctx.pushHistory();
        const w = ctx.toWorld(evt as PointerEvent);
        ctx.dragState = { kind: 'text', textId, offsetX: w.x - t.x, offsetY: w.y - t.y };
        ctx.refreshInspector();
      });
      elNode.addEventListener('dblclick', (evt) => {
        evt.stopPropagation();
        const textId = elNode.getAttribute('data-text-id')!;
        const t = doc.texts.find((item) => item.id === textId);
        if (!t) return;
        const next = window.prompt('编辑文字内容：', t.content);
        if (next !== null) {
          ctx.pushHistory();
          t.content = next;
          render();
          ctx.refreshInspector();
        }
      });
    });

    ctx.svg.querySelectorAll<SVGElement>('[data-wire-id],[data-wire-hit-id]').forEach((elNode) => {
      elNode.addEventListener('pointerdown', (evt) => {
        if ((evt as PointerEvent).button !== 0 || ctx.spaceDown || !ctx.isEditable('wires')) return;
        evt.stopPropagation();
        ctx.closeContextMenu();
        const wireId = (elNode.getAttribute('data-wire-id') || elNode.getAttribute('data-wire-hit-id'))!;
        const segIndex = Number(elNode.getAttribute('data-seg'));
        const wire = doc.wires.find((item) => item.id === wireId);
        if (!wire) return;
        ctx.clearSelection();
        ctx.selectedWireId = wireId;
        const a = wire.points[segIndex];
        const b = wire.points[segIndex + 1];
        if (!a || !b) return;
        ctx.pushHistory();
        ctx.dragState = { kind: 'segment', wireId, segIndex, horiz: Math.abs(a.y - b.y) < 1e-6 };
        render();
        ctx.refreshInspector();
      });
    });
    ctx.updateStatus();
  };

  return { renderPrimitives, buildGridMarkup, buildContentMarkup, buildCleanExportSvg, render };
}
