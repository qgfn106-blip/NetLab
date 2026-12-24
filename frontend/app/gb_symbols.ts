// GB/T 4728 器件符号：几何查询 + 画布绘制。
// 符号数据来自 gb_symbols_data.ts（由 netlab/core/compute/symbols/gb.json 生成，禁止手改）。
// 坐标系：gb.json 为 cartesian_y_up；画布世界坐标为 y 向下。
import { GB_SYMBOLS } from './gb_symbols_data.js';
import type { GbSymbolSpec, GbSymbolStyle } from './gb_symbols_data.js';

export type { GbSymbolPin, GbSymbolSpec, GbSymbolStyle } from './gb_symbols_data.js';

export interface GbDrawStyle {
  color: string;
  textColor?: string;
  lineWidth: number;
  fontFamily?: string;
  /** 引脚镜像：x | y | xy（与 node.data.mirror 一致）。 */
  mirror?: string;
}

/** 将数值吸附到指定网格步长，消除浮点 -0 与极小误差。 */
export function snapCoordToGrid(value: number, step: number): number {
  const safeStep = Number.isFinite(step) && step > 0 ? step : 1;
  const snapped = Math.round(value / safeStep) * safeStep;
  const cleaned = Math.round(snapped * 1e6) / 1e6;
  return Object.is(cleaned, -0) ? 0 : cleaned;
}

export function gbSymbolSpec(kind: unknown): GbSymbolSpec | null {
  if (typeof kind !== 'string' || !kind) return null;
  return Object.prototype.hasOwnProperty.call(GB_SYMBOLS, kind) ? GB_SYMBOLS[kind] : null;
}

export function gbSymbolPins(kind: unknown): GbSymbolSpec['pins'] {
  return gbSymbolSpec(kind)?.pins || [];
}

export function gbSymbolBBox(kind: unknown): readonly [number, number, number, number] | null {
  return gbSymbolSpec(kind)?.bbox || null;
}

// 符号局部坐标 (dx, dy) → 画布世界偏移（y 向下）。
// rotationDeg 为 node.data.rotation，正值在屏幕上顺时针旋转；
// 该公式与后端 SchemDraw `GBElement.at(center).theta(-rotation)` 的绘制结果一致。
export function gbSymbolOffset(dx: number, dy: number, rotationDeg: number): { x: number; y: number } {
  const rad = (rotationDeg * Math.PI) / 180;
  const cos = Math.cos(rad);
  const sin = Math.sin(rad);
  // 90° 整数倍旋转在三角函数下会留下 1e-16 级噪声；归一到 1e-9 精度，保证 AABB/引脚坐标可比。
  const x = dx * cos + dy * sin;
  const y = dx * sin - dy * cos;
  const clean = (value: number) => {
    const rounded = Math.round(value * 1e9) / 1e9;
    return Object.is(rounded, -0) ? 0 : rounded;
  };
  return { x: clean(x), y: clean(y) };
}

export function gbSymbolPinOffset(
  kind: unknown,
  pinName: unknown,
  rotationDeg: number,
  mirror = '',
): { dx: number; dy: number } | null {
  const name = String(pinName ?? '');
  const pin = gbSymbolPins(kind).find((item) => item.name === name);
  if (!pin) return null;
  // 与 drawGbSymbol 的 Canvas 变换同序：先在局部坐标镜像，再旋转到场景坐标。
  const lx = mirror.includes('x') ? -pin.x : pin.x;
  const ly = mirror.includes('y') ? -pin.y : pin.y;
  const offset = gbSymbolOffset(lx, ly, rotationDeg);
  return { dx: offset.x, dy: offset.y };
}

/** 返回吸附到指定细分网格步长后的引脚偏移，用于跨模式对齐校核与预览。 */
export function gbSymbolPinGridSnapOffset(
  kind: unknown,
  pinName: unknown,
  rotationDeg: number,
  mirror = '',
  step = 10,
): { dx: number; dy: number; residualX: number; residualY: number } | null {
  const raw = gbSymbolPinOffset(kind, pinName, rotationDeg, mirror);
  if (!raw) return null;
  const dx = snapCoordToGrid(raw.dx, step);
  const dy = snapCoordToGrid(raw.dy, step);
  return {
    dx,
    dy,
    residualX: Math.round((dx - raw.dx) * 1e6) / 1e6,
    residualY: Math.round((dy - raw.dy) * 1e6) / 1e6,
  };
}

// 旋转后符号包围盒（相对器件中心的偏移），用于命中测试与选择框。
export function gbSymbolWorldBBox(
  kind: unknown,
  rotationDeg: number,
): { x: number; y: number; w: number; h: number } | null {
  const bbox = gbSymbolBBox(kind);
  if (!bbox) return null;
  const [x0, y0, x1, y1] = bbox;
  const corners = [
    gbSymbolOffset(x0, y0, rotationDeg),
    gbSymbolOffset(x1, y0, rotationDeg),
    gbSymbolOffset(x1, y1, rotationDeg),
    gbSymbolOffset(x0, y1, rotationDeg),
  ];
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const corner of corners) {
    minX = Math.min(minX, corner.x);
    minY = Math.min(minY, corner.y);
    maxX = Math.max(maxX, corner.x);
    maxY = Math.max(maxY, corner.y);
  }
  return { x: minX, y: minY, w: maxX - minX, h: maxY - minY };
}

export function gbSymbolLabelOffset(
  kind: unknown,
  rotationDeg: number,
  role: string,
): { x: number; y: number; anchor: string } | null {
  const spec = gbSymbolSpec(kind);
  if (!spec) return null;
  const slots = spec.label_slots || [];
  const slot = slots.find((item) => item.role === role);
  if (!slot) return null;
  const offset = gbSymbolOffset(slot.x, slot.y, rotationDeg);
  return { x: offset.x, y: offset.y, anchor: slot.anchor || 'center' };
}

export function gbSymbolTextAlign(anchor: string): 'center' | 'left' | 'right' {
  if (anchor === 'start') return 'left';
  if (anchor === 'end') return 'right';
  return 'center';
}

// 把 gb.json 的声明式 primitive 画到画布：局部坐标经 rotate(θ) + scale(k, -k) 映射到屏幕。
// 返回 false 表示当前 kind 没有符号定义（调用方走旧方框兜底）。
export function drawGbSymbol(
  ctx: CanvasRenderingContext2D,
  kind: unknown,
  style: GbSymbolStyle,
  cx: number,
  cy: number,
  k: number,
  rotationDeg: number,
  draw: GbDrawStyle,
): boolean {
  const spec = gbSymbolSpec(kind);
  if (!spec) return false;
  const variant = spec.variants[style] || spec.variants.gb;
  const primitives = variant?.primitives || [];
  const fontFamily = draw.fontFamily || '"Microsoft YaHei", "Cascadia Code", Consolas, sans-serif';
  const textColor = draw.textColor || draw.color;
  ctx.save();
  ctx.translate(cx, cy);
  ctx.rotate((rotationDeg * Math.PI) / 180);
  const mirror = draw.mirror || '';
  ctx.scale(k * (mirror.includes('x') ? -1 : 1), -k * (mirror.includes('y') ? -1 : 1));
  ctx.strokeStyle = draw.color;
  ctx.fillStyle = draw.color;
  ctx.lineWidth = draw.lineWidth / Math.max(k, 0.0001);
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';
  for (const primitive of primitives) {
    if (primitive.type === 'line' || primitive.type === 'polyline') {
      const points = primitive.points || [];
      if (points.length < 2) continue;
      ctx.beginPath();
      ctx.moveTo(points[0][0], points[0][1]);
      for (let index = 1; index < points.length; index += 1) {
        ctx.lineTo(points[index][0], points[index][1]);
      }
      ctx.stroke();
    } else if (primitive.type === 'polygon') {
      const points = primitive.points || [];
      if (points.length < 3) continue;
      ctx.beginPath();
      ctx.moveTo(points[0][0], points[0][1]);
      for (let index = 1; index < points.length; index += 1) {
        ctx.lineTo(points[index][0], points[index][1]);
      }
      ctx.closePath();
      if (primitive.fill) ctx.fill();
      ctx.stroke();
    } else if (primitive.type === 'circle') {
      const center = primitive.center || [0, 0];
      ctx.beginPath();
      ctx.arc(center[0], center[1], primitive.radius || 0, 0, Math.PI * 2);
      ctx.stroke();
    } else if (primitive.type === 'arc') {
      const center = primitive.center || [0, 0];
      const width = primitive.width || 0;
      const height = primitive.height || 0;
      if (width <= 0 || height <= 0) continue;
      const theta1 = ((primitive.theta1 ?? 0) * Math.PI) / 180;
      const theta2 = ((primitive.theta2 ?? 180) * Math.PI) / 180;
      ctx.beginPath();
      ctx.ellipse(center[0], center[1], width / 2, height / 2, 0, theta1, theta2, false);
      ctx.stroke();
    } else if (primitive.type === 'text') {
      const text = primitive.text || '';
      if (!text) continue;
      const pos = primitive.pos || [0, 0];
      ctx.save();
      ctx.translate(pos[0], pos[1]);
      ctx.scale(1, -1); // 抵消 y 翻转，符号内文字保持正向
      ctx.fillStyle = textColor;
      ctx.font = `600 ${primitive.size || 9}px ${fontFamily}`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(text, 0, 0);
      ctx.restore();
    }
  }
  ctx.restore();
  return true;
}
