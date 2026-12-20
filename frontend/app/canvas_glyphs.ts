// 电路符号与 GB 符号绘制（S5-30 从 app.ts 迁出）
import { C, tokens } from './colors.js';
import { ctx } from './dom.js';
import { state, ui } from './state.js';
import { clamp } from '../app.utils.js';
import { deviceImplicitGroundPin, deviceInactive, deviceMirror, devicePinLocal, deviceRotation, deviceSupplyLabel, edgePathPoints, nodeRect } from './geometry.js';
import { deviceElementSpec, devicePins } from './device_pins.js';
import { nodeKindLabel } from './canvas_base.js';
import { drawGbSymbol, gbSymbolLabelOffset } from './gb_symbols.js';
import type { GbSymbolStyle } from './gb_symbols.js';
import type { AppearanceRec, BoxRec, NodeItem, PortSpec } from './types.js';

export function drawGbCircuitNode(ctx: CanvasRenderingContext2D, node: NodeItem, cx: number, cy: number, radius: number, accent: string, isSelected: boolean, isHovered: boolean, k: number, appearance: AppearanceRec = {}) {
    const gbStyle: GbSymbolStyle = state.ui?.symbol === 'classic' ? 'classic' : 'gb';
    const accentColor = C('#a8541f');
    const wireColor = appearance.strokeColor || tokens().edgeDefault;
    const lineWidth = isSelected ? 1.8 : isHovered ? 1.5 : clamp(1.15 * k, 0.9, 1.8);
    ctx.save();
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    if (node.kind === 'ground') {
      // GB 接地符号：竖线 + 三横线，几何取自 netlab/core/compute/symbols/gb.json。
      const color = appearance.strokeColor || (isSelected ? accentColor : isHovered ? tokens().edgeHover : tokens().labelText);
      drawGbSymbol(ctx, 'ground', gbStyle, cx, cy, k, 0, { color, textColor: color, lineWidth });
      if (isSelected || isHovered) drawGbTerminalHalo(ctx, cx, cy, 14 * k, 22 * k, -2 * k, isSelected);
      ctx.restore();
      return;
    }
    const edges = state.scene?.edges || [];
    let degree = 0;
    for (const edge of edges) {
      if (edge.kind !== 'wire' || edge.enabled === false) continue;
      if (edge.source === node.id || edge.target === node.id) degree += 1;
    }
    const hasName = typeof node.name === 'string' && node.name.trim() !== '';
    const highlight = isSelected ? accentColor : isHovered ? tokens().edgeHover : wireColor;
    if (degree >= 3) {
      // junction（三条及以上连接）：实心点。
      const r = Math.max(2.6, 3.2 * k);
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.fillStyle = highlight;
      ctx.fill();
    } else if (hasName) {
      // 命名端口：小空心圆；先用 destination-out 把圆内已画的导线/网格擦掉，再描边。
      const r = Math.max(3.0, 3.8 * k);
      ctx.save();
      ctx.globalCompositeOperation = 'destination-out';
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.fillStyle = '#000';
      ctx.fill();
      ctx.restore();
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.strokeStyle = highlight;
      ctx.lineWidth = isSelected ? 1.8 : clamp(1.3 * k, 1, 1.6);
      ctx.stroke();
    } else if (degree === 1) {
      // 无名悬空端点：小实心点。
      const r = Math.max(2.0, 2.4 * k);
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.fillStyle = highlight;
      ctx.fill();
    }
    if (isSelected || isHovered) {
      const r = Math.max(7.5, 9 * k);
      ctx.save();
      ctx.strokeStyle = isSelected ? C('rgba(168, 84, 31, 0.55)') : C('rgba(147, 166, 179, 0.45)');
      ctx.lineWidth = 1;
      if (isSelected) ctx.setLineDash([4, 3]);
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }
    ctx.restore();
  }

function drawGbTerminalHalo(ctx: CanvasRenderingContext2D, cx: number, cy: number, halfW: number, height: number, topOffset: number, isSelected: boolean) {
    ctx.save();
    ctx.strokeStyle = isSelected ? C('rgba(168, 84, 31, 0.55)') : C('rgba(147, 166, 179, 0.45)');
    ctx.lineWidth = 1;
    if (isSelected) ctx.setLineDash([4, 3]);
    const pad = 5;
    ctx.beginPath();
    ctx.rect(cx - halfW - pad, cy + topOffset - pad, halfW * 2 + pad * 2, height + pad * 2);
    ctx.stroke();
    ctx.restore();
}

export function drawGbFunctionGlyph(ctx: CanvasRenderingContext2D, node: NodeItem, cx: number, cy: number, radius: number, accent: string, isSelected: boolean, isHovered: boolean, k: number, appearance: AppearanceRec = {}) {
    const color = appearance.strokeColor || (isSelected ? C('#a8541f') : isHovered ? tokens().edgeHover : accent);
    const R = radius * 0.92;
    const fontPx = Math.max(10, Math.round(R * 0.8));
    ctx.save();
    ctx.strokeStyle = color;
    ctx.fillStyle = appearance.textColor || color;
    ctx.lineWidth = isSelected ? 1.8 : clamp(1.15 * k, 0.9, 1.8);
    ctx.lineJoin = 'round';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.font = `600 ${fontPx}px "Cascadia Code", Consolas, monospace`;
    const kind = node.kind;
    if (kind === 'sum') {
      ctx.beginPath(); ctx.arc(cx, cy, R, 0, Math.PI * 2); ctx.stroke();
      ctx.fillText('Σ', cx, cy + 1);
    } else if (kind === 'gain') {
      ctx.beginPath();
      ctx.moveTo(cx - R * 0.72, cy - R * 0.75);
      ctx.lineTo(cx - R * 0.72, cy + R * 0.75);
      ctx.lineTo(cx + R * 0.9, cy);
      ctx.closePath();
      ctx.stroke();
      ctx.font = `600 ${Math.round(fontPx * 0.72)}px "Cascadia Code", Consolas, monospace`;
      ctx.fillText('K', cx - R * 0.18, cy + 1);
    } else if (kind === 'integrate') {
      ctx.strokeRect(cx - R * 0.62, cy - R * 0.58, R * 1.24, R * 1.16);
      ctx.fillText('∫', cx, cy + 1);
    } else if (kind === 'lag') {
      ctx.strokeRect(cx - R * 0.66, cy - R * 0.58, R * 1.32, R * 1.16);
      ctx.font = `600 ${Math.round(fontPx * 0.62)}px "Cascadia Code", Consolas, monospace`;
      ctx.fillText('1/(1+τs)', cx, cy + 1);
    } else if (kind === 'expression') {
      ctx.strokeRect(cx - R * 0.62, cy - R * 0.55, R * 1.24, R * 1.1);
      ctx.fillText('f(x)', cx, cy + 1);
    } else if (kind === 'oscillator') {
      ctx.beginPath(); ctx.arc(cx, cy, R * 0.82, 0, Math.PI * 2); ctx.stroke();
      ctx.fillText('~', cx, cy + 1);
    } else if (kind === 'signal') {
      ctx.beginPath(); ctx.arc(cx, cy, R * 0.82, 0, Math.PI * 2); ctx.stroke();
      ctx.fillText('s', cx, cy + 1);
    } else if (kind === 'manual') {
      ctx.beginPath(); ctx.arc(cx, cy, R * 0.82, 0, Math.PI * 2); ctx.stroke();
      ctx.fillText('M', cx, cy + 1);
    } else if (kind === 'module_input' || kind === 'module_output') {
      ctx.beginPath(); ctx.arc(cx, cy, R * 0.7, 0, Math.PI * 2); ctx.stroke();
      ctx.fillText(kind === 'module_input' ? 'I' : 'O', cx, cy + 1);
    } else if (kind === 'block') {
      const hw = R * 0.72;
      const hh = R * 0.5;
      ctx.strokeRect(cx - hw, cy - hh, hw * 2, hh * 2);
      ctx.font = `600 ${Math.round(fontPx * 0.7)}px "Cascadia Code", Consolas, monospace`;
      ctx.fillText('B', cx, cy + 1);
    } else {
      ctx.beginPath(); ctx.arc(cx, cy, R * 0.72, 0, Math.PI * 2); ctx.stroke();
      ctx.font = `600 ${Math.round(fontPx * 0.55)}px "Cascadia Code", Consolas, monospace`;
      ctx.fillText(String(nodeKindLabel(node) || kind).slice(0, 2), cx, cy + 1);
    }
    ctx.restore();
  }

// M1：GB/T 4728 器件符号绘制（SchemDraw 同源 gb.json）。
// 未收录 element 的器件仍走旧的矩形 + 居中标签兜底。
export function drawGbDeviceNode(
  ctx: CanvasRenderingContext2D,
  node: NodeItem,
  rect: BoxRec,
  accent: string,
  isSelected: boolean,
  isHovered: boolean,
  k: number,
  appearance: AppearanceRec = {},
) {
    const element = String(node?.params?.element || '');
    const spec = deviceElementSpec(node);
    const color = appearance.strokeColor || (isSelected ? C('#a8541f') : isHovered ? tokens().edgeHover : accent);
    const inactive = Boolean(state.sim?.running) && deviceInactive(node);
    const baseFill = appearance.fillColor || C('#faf8f2');
    const textColor = appearance.textColor || color;
    const rotation = deviceRotation(node);
    const style: GbSymbolStyle = state.ui?.symbol === 'classic' ? 'classic' : 'gb';
    const cx = Number(rect.cx);
    const cy = Number(rect.cy);
    const strokeWidth = isSelected ? 1.8 : 1.2;

    ctx.save();
    ctx.strokeStyle = color;
    ctx.fillStyle = baseFill;
    ctx.lineWidth = strokeWidth;

    if (inactive) {
      // 停用器件：红晕 + 红色描边，符号几何保持不变。
      ctx.save();
      ctx.shadowColor = tokens().dangerShadow;
      ctx.shadowBlur = 16 * k;
      ctx.strokeStyle = C('#dc2626');
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.rect(rect.x, rect.y, rect.w, rect.h);
      ctx.stroke();
      ctx.restore();
    }

    if (isSelected) {
      // 选中框：旋转后包围盒外扩 3px，虚线弱化，不遮挡符号本体。
      ctx.save();
      ctx.setLineDash([4, 3]);
      ctx.strokeStyle = C('rgba(168, 84, 31, 0.55)');
      ctx.lineWidth = 1;
      ctx.strokeRect(rect.x - 3, rect.y - 3, rect.w + 6, rect.h + 6);
      ctx.restore();
    }

    const drew = drawGbSymbol(ctx, element, style, cx, cy, k, rotation, {
      color,
      textColor,
      lineWidth: strokeWidth,
      mirror: deviceMirror(node),
    });

    if (!drew) {
      // 兜底：未收录的 element 保留旧方框 + 居中标签。
      ctx.beginPath();
      ctx.rect(rect.x, rect.y, rect.w, rect.h);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = textColor;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.font = `600 ${clamp(9 * k, 7, 12)}px "Cascadia Code", Consolas, monospace`;
      ctx.fillText(
        String(spec?.label || node?.params?.block_name || element || '器件'),
        cx,
        cy,
      );
    } else {
      drawGbDeviceLabels(ctx, node, element, rotation, cx, cy, k, textColor, rect);
    }

    const showNames = k > 0.55 && state.ui.showPins !== false;
    for (const pin of devicePins(node)) {
      const local = devicePinLocal(node, pin);
      const px = cx + local.x * k;
      const py = cy + local.y * k;
      if (!drew) {
        // 旧方框模式：引脚端点向框内收一段，表示引脚属于器件本体。
        const stub = 8 * k;
        ctx.save();
        ctx.strokeStyle = color;
        ctx.lineWidth = Math.max(1, 1.1 * k);
        ctx.beginPath();
        if (local.side === 'left') {
          ctx.moveTo(px, py);
          ctx.lineTo(px + stub, py);
        } else if (local.side === 'right') {
          ctx.moveTo(px, py);
          ctx.lineTo(px - stub, py);
        } else if (local.side === 'top') {
          ctx.moveTo(px, py);
          ctx.lineTo(px, py + stub);
        } else {
          ctx.moveTo(px, py);
          ctx.lineTo(px, py - stub);
        }
        ctx.stroke();
        ctx.restore();
      }
      ctx.beginPath();
      ctx.arc(px, py, (drew ? 2.2 : 2.8) * k, 0, Math.PI * 2);
      ctx.fillStyle = pin.required ? color : tokens().pinFill;
      ctx.fill();
      if (showNames) {
        const supply = deviceSupplyLabel(node, pin);
        const text = supply || String(pin.name || '');
        ctx.save();
        ctx.fillStyle = C('#6f695f');
        ctx.font = `${clamp(6.5 * k, 4.5, 9)}px "Cascadia Code", Consolas, monospace`;
        ctx.textBaseline = 'middle';
        // 引脚名放在出线方向的一侧（左/右引脚放上方，上/下引脚放右侧），不压在导线上。
        if (local.side === 'left') {
          ctx.textAlign = 'center';
          ctx.fillText(text, px, py - 8 * k);
        } else if (local.side === 'right') {
          ctx.textAlign = 'center';
          ctx.fillText(text, px, py - 8 * k);
        } else if (local.side === 'top') {
          ctx.textAlign = 'left';
          ctx.fillText(text, px + 5 * k, py);
        } else {
          ctx.textAlign = 'left';
          ctx.fillText(text, px + 5 * k, py);
        }
        ctx.restore();
      }
    }
    const implicitPin = deviceImplicitGroundPin(node);
    const implicitSpec = implicitPin ? devicePins(node).find((pin) => pin.name === implicitPin) : null;
    if (implicitPin && implicitSpec) {
      const local = devicePinLocal(node, implicitSpec);
      const px = cx + local.x * k;
      const py = cy + local.y * k;
      ctx.beginPath();
      ctx.arc(px, py, 2.2 * k, 0, Math.PI * 2);
      ctx.fillStyle = color;
      ctx.fill();
    }
    ctx.restore();
}

const DEVICE_VALUE_UNITS: Array<[string, string]> = [
  ['R', 'Ω'],
  ['C', 'F'],
  ['L', 'H'],
  ['V', 'V'],
  ['I', 'A'],
];

// 数值格式对齐后端 Python `format(value, ".6g")` 的常用分支。
function formatDeviceValue(value: number): string {
  if (!Number.isFinite(value)) return '';
  if (value === 0) return '0';
  const abs = Math.abs(value);
  if (abs >= 1e-4 && abs < 1e6) return String(Number(value.toPrecision(6)));
  return value
    .toExponential(5)
    .replace(/(\.\d*?)0+e/, '$1e')
    .replace(/\.e/, 'e')
    .replace('e+', 'e');
}

export function deviceValueText(node: NodeItem): string {
  const params = (node?.params || {}) as Record<string, unknown>;
  const parts: string[] = [];
  for (const [key, unit] of DEVICE_VALUE_UNITS) {
    if (!Object.prototype.hasOwnProperty.call(params, key)) continue;
    const raw = params[key];
    if (raw === null || raw === undefined || typeof raw === 'boolean') continue;
    const value = Number(raw);
    if (!Number.isFinite(value)) continue;
    parts.push(`${formatDeviceValue(value)}${unit}`);
  }
  return parts.join(' / ');
}

function drawGbDeviceLabels(
  ctx: CanvasRenderingContext2D,
  node: NodeItem,
  element: string,
  rotation: number,
  cx: number,
  cy: number,
  k: number,
  textColor: string,
  rect: BoxRec,
) {
  const obstacles = gbLabelObstacles();
  const designator = String(node?.name || '');
  if (designator) {
    const fontPx = clamp(10.5 * k, 7, 13);
    ctx.save();
    ctx.fillStyle = textColor;
    ctx.font = `600 ${fontPx}px "Cascadia Code", Consolas, monospace`;
    const box = pickGbLabelBox(ctx, designator, element, rotation, 'designator', cx, cy, k, rect, fontPx, obstacles);
    if (box) {
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(designator, (box.left + box.right) / 2, (box.top + box.bottom) / 2);
      placedGbLabels.push(box);
    }
    ctx.restore();
  }
  const value = deviceValueText(node);
  if (value && k > 0.5 && state.ui.cardValue !== false) {
    const fontPx = clamp(8.5 * k, 5.5, 11);
    ctx.save();
    ctx.fillStyle = C('#6f695f');
    ctx.font = `500 ${fontPx}px "Cascadia Code", Consolas, monospace`;
    const box = pickGbLabelBox(ctx, value, element, rotation, 'value', cx, cy, k, rect, fontPx, obstacles);
    if (box) {
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(value, (box.left + box.right) / 2, (box.top + box.bottom) / 2);
      placedGbLabels.push(box);
    }
    ctx.restore();
  }
}

interface LabelBox {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

type LabelPlacement = 'left' | 'right' | 'above' | 'below' | 'center';

let placedGbLabels: LabelBox[] = [];
let gbLabelObstacleCache: { deviceBoxes: LabelBox[]; wireSegments: number[][] } | null = null;

// 每帧绘制节点前清空已放置标签与障碍缓存，供后续器件标签避让（与后端 `_place_label` 同思路）。
export function resetGbLabelPlacement(): void {
  placedGbLabels = [];
  gbLabelObstacleCache = null;
}

function overlapArea(a: LabelBox, b: LabelBox): number {
  const w = Math.min(a.right, b.right) - Math.max(a.left, b.left);
  const h = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
  return w > 0 && h > 0 ? w * h : 0;
}

// Liang–Barsky：线段与轴对齐矩形是否有非空交集。
function segmentHitsBox(x1: number, y1: number, x2: number, y2: number, box: LabelBox): boolean {
  let t0 = 0;
  let t1 = 1;
  const dx = x2 - x1;
  const dy = y2 - y1;
  const p = [-dx, dx, -dy, dy];
  const q = [x1 - box.left, box.right - x1, y1 - box.top, box.bottom - y1];
  for (let i = 0; i < 4; i += 1) {
    if (Math.abs(p[i]) < 1e-12) {
      if (q[i] < 0) return false;
      continue;
    }
    const r = q[i] / p[i];
    if (p[i] < 0) {
      if (r > t1) return false;
      if (r > t0) t0 = r;
    } else {
      if (r < t0) return false;
      if (r < t1) t1 = r;
    }
  }
  return t0 <= t1;
}

function placementFor(dx: number, dy: number): LabelPlacement {
  if (Math.abs(dx) >= Math.abs(dy)) return dx >= 0 ? 'right' : 'left';
  return dy >= 0 ? 'below' : 'above';
}

function labelBoxAt(x: number, y: number, width: number, height: number, placement: LabelPlacement): LabelBox {
  if (placement === 'right') return { left: x, top: y - height / 2, right: x + width, bottom: y + height / 2 };
  if (placement === 'left') return { left: x - width, top: y - height / 2, right: x, bottom: y + height / 2 };
  if (placement === 'above') return { left: x - width / 2, top: y - height, right: x + width / 2, bottom: y };
  if (placement === 'below') return { left: x - width / 2, top: y, right: x + width / 2, bottom: y + height };
  return { left: x - width / 2, top: y - height / 2, right: x + width / 2, bottom: y + height / 2 };
}

interface LabelAnchor {
  x: number;
  y: number;
  placement: LabelPlacement;
}

function gbLabelCandidates(
  element: string,
  rotation: number,
  role: string,
  cx: number,
  cy: number,
  k: number,
  rect: BoxRec,
): LabelAnchor[] {
  const out: LabelAnchor[] = [];
  const slot = gbSymbolLabelOffset(element, rotation, role);
  if (slot) {
    const length = Math.hypot(slot.x, slot.y);
    if (length > 1e-6) {
      const ux = slot.x / length;
      const uy = slot.y / length;
      // 优先沿默认 slot 方向逐步外移（避免压住导线），再试反向。
      for (const sign of [1, -1]) {
        for (const factor of [1, 1.25, 1.5, 1.8, 2.2, 2.8, 3.4, 4.2]) {
          const distance = length * k * factor * sign;
          const dx = ux * distance;
          const dy = uy * distance;
          out.push({ x: cx + dx, y: cy + dy, placement: placementFor(dx, dy) });
        }
      }
    }
  }
  // 兜底：贴着器件包围盒四周 / 四角向外找空位。
  const left = rect.x;
  const top = rect.y;
  const right = rect.x + rect.w;
  const bottom = rect.y + rect.h;
  const midX = (left + right) / 2;
  const midY = (top + bottom) / 2;
  for (const gap of [8, 12, 16, 22, 30, 40, 52, 68]) {
    const g = gap * k;
    out.push(
      { x: left - g, y: midY, placement: 'left' },
      { x: right + g, y: midY, placement: 'right' },
      { x: midX, y: top - g, placement: 'above' },
      { x: midX, y: bottom + g, placement: 'below' },
      { x: left - g, y: top - g, placement: 'left' },
      { x: right + g, y: top - g, placement: 'right' },
      { x: left - g, y: bottom + g, placement: 'left' },
      { x: right + g, y: bottom + g, placement: 'right' },
    );
  }
  return out;
}

function gbLabelObstacles(): { deviceBoxes: LabelBox[]; wireSegments: number[][] } {
  if (gbLabelObstacleCache) return gbLabelObstacleCache;
  const deviceBoxes: LabelBox[] = [];
  for (const item of state.scene?.nodes || []) {
    if (item.kind !== 'device') continue;
    const r = nodeRect(item);
    deviceBoxes.push({ left: r.x, top: r.y, right: r.x + r.w, bottom: r.y + r.h });
  }
  const wireSegments: number[][] = [];
  for (const edge of state.scene?.edges || []) {
    if (edge.kind !== 'wire') continue;
    const points = edgePathPoints(edge);
    if (!points) continue;
    for (let i = 0; i + 1 < points.length; i += 1) {
      wireSegments.push([points[i].x, points[i].y, points[i + 1].x, points[i + 1].y]);
    }
  }
  gbLabelObstacleCache = { deviceBoxes, wireSegments };
  return gbLabelObstacleCache;
}

function pickGbLabelBox(
  ctx: CanvasRenderingContext2D,
  text: string,
  element: string,
  rotation: number,
  role: string,
  cx: number,
  cy: number,
  k: number,
  rect: BoxRec,
  fontPx: number,
  obstacles: { deviceBoxes: LabelBox[]; wireSegments: number[][] },
): LabelBox | null {
  const width = ctx.measureText(text).width;
  const candidates = gbLabelCandidates(element, rotation, role, cx, cy, k, rect);
  let best: LabelBox | null = null;
  let bestScore = Infinity;
  for (const candidate of candidates) {
    const box = labelBoxAt(candidate.x, candidate.y, width, fontPx, candidate.placement);
    let score = 0;
    for (const other of obstacles.deviceBoxes) score += overlapArea(box, other) * 100;
    for (const seg of obstacles.wireSegments) {
      if (segmentHitsBox(seg[0], seg[1], seg[2], seg[3], box)) score += 10000;
    }
    for (const placed of placedGbLabels) score += overlapArea(box, placed) * 10;
    if (score < bestScore) {
      bestScore = score;
      best = box;
    }
    if (score === 0) break;
  }
  return best;
}

export function drawClassicDeviceNode(ctx: CanvasRenderingContext2D, node: NodeItem, rect: BoxRec, accent: string, isSelected: boolean, isHovered: boolean, k: number, appearance: AppearanceRec = {}) {
    const color = appearance.strokeColor || (isSelected ? C('#a8541f') : isHovered ? tokens().edgeHover : accent);
    const inactive = Boolean(state.sim?.running) && deviceInactive(node);
    ctx.save();
    ctx.strokeStyle = color;
    ctx.lineWidth = isSelected ? 1.8 : 1.2;
    ctx.fillStyle = appearance.fillColor || C('#faf8f2');
    if (inactive) {
      // R21/D43：运行中未参与求解的器件红色辉光（停止后恢复）。
      ctx.save();
      ctx.shadowColor = tokens().dangerShadow;
      ctx.shadowBlur = 16 * k;
      ctx.strokeStyle = C('#dc2626');
      ctx.lineWidth = 2;
      ctx.strokeRect(rect.x, rect.y, rect.w, rect.h);
      ctx.restore();
      ctx.strokeStyle = color;
      ctx.lineWidth = isSelected ? 1.8 : 1.2;
    }
    ctx.beginPath();
    ctx.rect(rect.x, rect.y, rect.w, rect.h);
    ctx.fill();
    ctx.stroke();
    const spec = deviceElementSpec(node);
    const cx = rect.cx as number;
    const cy = rect.cy as number;
    ctx.fillStyle = appearance.textColor || color;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.font = `600 ${clamp(9 * k, 7, 12)}px "Cascadia Code", Consolas, monospace`;
    ctx.fillText((spec?.label || node.params?.block_name || node.params?.element || '器件') as string, cx, cy);
    const showNames = k > 0.55 && state.ui.showPins !== false;
    for (const pin of devicePins(node)) {
      const local = devicePinLocal(node, pin);
      const px = cx + local.x * k;
      const py = cy + local.y * k;
      const inwardX = local.side === 'left' ? 1 : local.side === 'right' ? -1 : 0;
      const inwardY = local.side === 'bottom' ? -1 : local.side === 'top' ? 1 : 0;
      if (inwardX || inwardY) {
        ctx.beginPath();
        ctx.moveTo(px, py);
        ctx.lineTo(px + inwardX * 8 * k, py + inwardY * 8 * k);
        ctx.stroke();
      }
      ctx.beginPath();
      ctx.arc(px, py, 2.8 * k, 0, Math.PI * 2);
      ctx.fillStyle = pin.required ? color : tokens().pinFill;
      ctx.fill();
      if (showNames) {
        const label = deviceSupplyLabel(node, pin);
        ctx.fillStyle = C('#6f695f');
        ctx.font = `${clamp(6.5 * k, 4.5, 9)}px "Cascadia Code", Consolas, monospace`;
        if (local.side === 'left') {
          ctx.textAlign = 'right';
          ctx.fillText(label, px - 7 * k, py);
        } else if (local.side === 'right') {
          ctx.textAlign = 'left';
          ctx.fillText(label, px + 7 * k, py);
        } else if (local.side === 'top') {
          ctx.textAlign = 'center';
          ctx.fillText(label, px, py - 10 * k);
        } else {
          ctx.textAlign = 'center';
          ctx.fillText(label, px, py + 10 * k);
        }
      }
    }
    const implicitPin = deviceImplicitGroundPin(node);
    if (implicitPin) {
      // R21/D43：单端电源的空脚画接地标记（可见，不是隐藏接地）。
      const local = devicePinLocal(node, (devicePins(node).find((pin: PortSpec) => pin.name === implicitPin) as PortSpec));
      const gx = cx + local.x * k;
      const gy = cy + local.y * k;
      const dir = local.side === 'top' ? -1 : 1;
      ctx.strokeStyle = C('#6f695f');
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(gx, gy);
      ctx.lineTo(gx, gy + dir * 6 * k);
      ctx.stroke();
      for (let row = 0; row < 3; row += 1) {
        const half = (5 - row * 1.4) * k;
        const y = gy + dir * (6 + row * 4) * k;
        ctx.beginPath();
        ctx.moveTo(gx - half, y);
        ctx.lineTo(gx + half, y);
        ctx.stroke();
      }
      if (showNames) {
        ctx.fillStyle = C('#6f695f');
        ctx.font = `${clamp(6 * k, 4.2, 8.5)}px "Cascadia Code", Consolas, monospace`;
        ctx.textAlign = 'center';
        ctx.fillText('自动接地', gx, gy + dir * 22 * k);
      }
    }
    ctx.restore();
  }
