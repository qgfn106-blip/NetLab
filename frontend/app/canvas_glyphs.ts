// 电路符号与 GB 符号绘制（S5-30 从 app.ts 迁出）
import { C, tokens } from './colors.js';
import { ctx } from './dom.js';
import { state, ui } from './state.js';
import { clamp } from '../app.utils.js';
import { deviceImplicitGroundPin, deviceInactive, devicePinLocal, deviceRotation, deviceSupplyLabel } from './geometry.js';
import { deviceElementSpec, devicePins } from './device_pins.js';
import { nodeKindLabel } from './canvas_base.js';
import { drawGbSymbol, gbSymbolLabelOffset, gbSymbolTextAlign } from './gb_symbols.js';
import type { GbSymbolStyle } from './gb_symbols.js';
import type { AppearanceRec, BoxRec, NodeItem, PortSpec } from './types.js';

export function drawGbCircuitNode(ctx: CanvasRenderingContext2D, node: NodeItem, cx: number, cy: number, radius: number, accent: string, isSelected: boolean, isHovered: boolean, k: number, appearance: AppearanceRec = {}) {
    const style = state.ui?.nodeStyle || 'circle';
    const color = appearance.strokeColor || (isSelected ? C('#a8541f') : isHovered ? tokens().edgeHover : tokens().labelText);
    ctx.save();
    ctx.strokeStyle = color;
    ctx.fillStyle = appearance.fillColor || C('#faf8f2');
    ctx.lineWidth = isSelected ? 1.8 : 1.2;
    if (node.kind === 'ground') {
      const top = cy - radius * 0.5;
      ctx.beginPath();
      ctx.moveTo(cx, top);
      ctx.lineTo(cx, cy + 2);
      ctx.stroke();
      const bars = [[15, 6], [10, 10], [5, 14]];
      for (const [width, offset] of bars) {
        ctx.beginPath();
        ctx.moveTo(cx - width / 2, cy + offset);
        ctx.lineTo(cx + width / 2, cy + offset);
        ctx.stroke();
      }
      if (isSelected) {
        ctx.beginPath();
        ctx.arc(cx, cy, Math.max(radius, 12) + 4, 0, Math.PI * 2);
        ctx.strokeStyle = C('rgba(168, 84, 31, 0.45)');
        ctx.stroke();
      }
      ctx.restore();
      return;
    }
    if (style === 'dot') {
      ctx.beginPath();
      ctx.arc(cx, cy, 4.2, 0, Math.PI * 2);
      ctx.fillStyle = isSelected ? C('#a8541f') : accent;
      ctx.fill();
    } else if (style === 'box') {
      ctx.beginPath();
      ctx.rect(cx - 10, cy - 7, 20, 14);
      ctx.fill();
      ctx.stroke();
    } else {
      ctx.beginPath();
      ctx.arc(cx, cy, 5.5, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }
    if (isSelected) {
      ctx.beginPath();
      ctx.arc(cx, cy, 10.5, 0, Math.PI * 2);
      ctx.strokeStyle = C('rgba(168, 84, 31, 0.6)');
      ctx.lineWidth = 1;
      ctx.stroke();
    }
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
      drawGbDeviceLabels(ctx, node, element, rotation, cx, cy, k, textColor);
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
        if (local.side === 'left') {
          ctx.textAlign = 'right';
          ctx.fillText(text, px - 7 * k, py);
        } else if (local.side === 'right') {
          ctx.textAlign = 'left';
          ctx.fillText(text, px + 7 * k, py);
        } else if (local.side === 'top') {
          ctx.textAlign = 'center';
          ctx.fillText(text, px, py - 10 * k);
        } else {
          ctx.textAlign = 'center';
          ctx.fillText(text, px, py + 10 * k);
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
) {
  const designator = String(node?.name || '');
  if (designator) {
    const slot = gbSymbolLabelOffset(element, rotation, 'designator');
    if (slot) {
      ctx.save();
      ctx.fillStyle = textColor;
      ctx.font = `600 ${clamp(10.5 * k, 7, 13)}px "Cascadia Code", Consolas, monospace`;
      ctx.textAlign = gbSymbolTextAlign(slot.anchor);
      ctx.textBaseline = 'middle';
      ctx.fillText(designator, cx + slot.x * k, cy + slot.y * k);
      ctx.restore();
    }
  }
  const value = deviceValueText(node);
  if (value && k > 0.5 && state.ui.cardValue !== false) {
    const slot = gbSymbolLabelOffset(element, rotation, 'value');
    if (slot) {
      ctx.save();
      ctx.fillStyle = C('#6f695f');
      ctx.font = `500 ${clamp(8.5 * k, 5.5, 11)}px "Cascadia Code", Consolas, monospace`;
      ctx.textAlign = gbSymbolTextAlign(slot.anchor);
      ctx.textBaseline = 'middle';
      ctx.fillText(value, cx + slot.x * k, cy + slot.y * k);
      ctx.restore();
    }
  }
}
